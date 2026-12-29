from pathlib import Path
import numpy as np, pandas as pd, streamlit as st

st.set_page_config(page_title="SIP PKP/PPKP norms", layout="wide")
raw = pd.read_csv(Path(__file__).with_name("data.csv"))
TASKS = list(raw.columns[8:28])
HOURS = [6,3,6,3,6,.29,12,3,3,3,12,1.25,12,6,6,3,6,3,3,6]
METHODS = ["Time-weighted share of each task", "Count x hours", "All tasks equal"]

def whole(q, total):
    """Round to whole posts without changing the total (largest remainder)."""
    base = np.floor(q + 1e-9).astype(int)
    base.loc[(q - base).sort_values(ascending=False).index[:int(total) - base.sum()]] += 1
    return base

def with_floor(idx, total, floor):
    lo, hi = 0.0, total / idx[idx > 0].min()
    for _ in range(100):
        k = (lo + hi) / 2
        lo, hi = (k, hi) if np.maximum(floor, k * idx).sum() < total else (lo, k)
    return whole(np.maximum(floor, hi * idx), total)

def allot_pkp(load, total):
    """One PKP per PTJ first (heaviest first), then each extra to the highest load per PKP."""
    n = pd.Series(0, index=load.index)
    n.loc[load.sort_values(ascending=False).index[:total]] = 1
    for _ in range(total - n.sum()):
        n[(load / n.where(n > 0)).idxmax()] += 1
    return n

st.title("Norms for distributing PKP and PPKP")
st.caption("Draft for discussion. It shares out existing posts and does not create new ones.")

with st.sidebar:
    phase = st.radio("Redistribution", ["Phase 1: within each state", "Phase 2: across Malaysia"])
    contract = st.checkbox("Count 2025 contract posts", True)
    floor = st.number_input("Minimum PPKP per district", 0, 15, 6)
    span = st.number_input("Target PPKP per PKP", 5, 60, 25)
    method = st.selectbox("Task weighting", METHODS)
    with st.expander("Hours per task"):
        ed = st.data_editor(pd.DataFrame({"Task": TASKS, "Hours": HOURS}), hide_index=True, disabled=["Task"])
    hours = ed["Hours"].fillna(0).clip(lower=0).to_numpy(float)

raw["PPKP now"] = raw["PPKP"] + raw["PPKP kontrak"] * contract
raw["PKP now"] = raw["PKP"] + raw["PKP kontrak"] * contract
key = ["Negeri", "Beban digabung ke"]
work = raw.groupby(key, sort=False)[TASKS].sum()
own = raw[raw.Daerah == raw["Beban digabung ke"]].set_index(key)
d = own[["Status PTJ", "PPKP now", "PKP now"]].join(work).reset_index().rename(columns={key[1]: "Daerah"})
W = d[TASKS].to_numpy(float)
T = W.sum(0); T[T == 0] = 1
weight = [hours / T, hours, 1 / T][METHODS.index(method)]
if not (W @ weight).sum() > 0:
    st.error("Enter hours above zero for at least one task."); st.stop()
d["Workload %"] = W @ weight / (W @ weight).sum() * 100
national = phase.startswith("Phase 2")
groups = [d.index] if national else [g.index for _, g in d.groupby("Negeri", sort=False)]
d["PPKP norm"], d["PKP norm"] = 0, 0
for g in groups:
    x = d.loc[g]
    total = int(x["PPKP now"].sum())
    if floor * len(x) > total:
        st.error(f"The minimum of {floor} needs more PPKP than are available. Lower it."); st.stop()
    if national:
        d.loc[g, "PPKP norm"] = with_floor(x["Workload %"], total, floor)
    else:
        q = floor + (total - floor * len(x)) * x["Workload %"] / x["Workload %"].sum()
        d.loc[g, "PPKP norm"] = whole(q, total)
# PKP sit at PTJ offices; PPKP in non-PTJ districts are spread over the state's PTJ offices
ptj = d[d["Status PTJ"] == "PTJ"]
own_n = ptj["PPKP norm"]
state_all = d.groupby("Negeri")["PPKP norm"].sum()
load = own_n * ptj["Negeri"].map(state_all) / own_n.groupby(ptj["Negeri"]).transform("sum")
for g in groups:
    i = ptj.index[ptj.index.isin(g)]
    d.loc[i, "PKP norm"] = allot_pkp(load[i], int(d.loc[g, "PKP now"].sum()))
d["PPKP change"] = d["PPKP norm"] - d["PPKP now"]
d["PKP change"] = d["PKP norm"] - d["PKP now"]
d["PPKP per PKP"] = (load / d["PKP norm"].where(d["PKP norm"] > 0)).round(1)
cols = ["PPKP now", "PPKP norm", "PPKP change", "PKP now", "PKP norm", "PKP change"]

rec, *tabs = st.tabs(["Recommended plan", "States", "Districts", "Explain a district", "How the norms work", "Geography scenario"])
with tabs[0]:
    pk, pp = int(d["PKP now"].sum()), int(d["PPKP now"].sum())
    a, b, c, e = st.columns(4)
    a.metric("PPKP posts", f"{pp:,}")
    b.metric("PKP posts", pk)
    c.metric("PPKP who would move", f"{int(d['PPKP change'].clip(lower=0).sum()):,}")
    e.metric("PPKP per PKP", f"{pp / pk:.0f}" if pk else "no PKP", help=f"Target is {span}")
    s = d.groupby("Negeri", sort=False)[cols].sum()
    s[f"PKP short of 1:{span}"] = (np.ceil(s["PPKP norm"] / span).astype(int) - s["PKP norm"]).clip(lower=0)
    st.dataframe(s, width="stretch")
    st.bar_chart(s["PPKP change"], horizontal=True)
with tabs[1]:
    pick = st.multiselect("State", list(d.Negeri.unique()))
    view = d[d.Negeri.isin(pick)] if pick else d
    view = view[["Negeri", "Daerah", "Status PTJ", "Workload %"] + cols + ["PPKP per PKP"]]
    st.dataframe(view, hide_index=True, width="stretch")
    st.download_button("Download table (CSV)", view.to_csv(index=False), "norms.csv")
with tabs[2]:
    st_name = st.selectbox("State ", list(d.Negeri.unique()))
    dist = st.selectbox("District", list(d[d.Negeri == st_name].Daerah))
    i = d.index[(d.Negeri == st_name) & (d.Daerah == dist)][0]
    r = d.loc[i]
    a, b = st.columns(2)
    a.metric("PPKP norm", int(r["PPKP norm"]), f"{int(r['PPKP change']):+} from {int(r['PPKP now'])}", delta_color="off")
    b.metric("PKP norm", int(r["PKP norm"]), f"{int(r['PKP change']):+} from {int(r['PKP now'])}", delta_color="off")
    pool = d if national else d[d.Negeri == st_name]
    st.write(f"{dist} carries **{r['Workload %'] / pool['Workload %'].sum():.1%}** of the weighted workload "
             f"and receives **{r['PPKP norm'] / pool['PPKP norm'].sum():.1%}** of PPKP posts "
             f"{'nationally' if national else 'in ' + st_name}. The minimum is {floor}.")
    merged = raw[(raw.Negeri == st_name) & (raw["Beban digabung ke"] == dist) & (raw.Daerah != dist)].Daerah
    if len(merged):
        st.write("Includes the workload of " + ", ".join(merged) + ".")
    if r["Status PTJ"] != "PTJ":
        st.write("No PKP is placed here because this is not a PTJ office. Supervision comes from the parent PTJ.")
    part = W * weight
    st.write("What drives this district's workload (share of its own index):")
    st.bar_chart(pd.Series(part[i] / part[i].sum() * 100, index=TASKS, name="%"), horizontal=True)
with tabs[3]:
    st.markdown(f"""
### Recommended plan
**Step 1. Fill every district to {floor} PPKP first.** This protects the smallest teams. The source is the template answer (30/11/2026): six or more, for outbreak response and duty rotation, covering early investigation, disease and vector control, inspection, enforcement, field logistics, health education and reporting.

**Step 2. Adjust within each state by workload, with limits of 5% loss and 10% gain.** These limits are a management decision to keep services running in the first year, not an official standard. They keep early moves small while task units, data period and travel are unconfirmed. Review after 12 months before widening them.

**No posts cross state lines, so no state geography factor is needed.** State totals of PPKP stay as they are. Travel differences within a state are still not measured; the minimum and the loss limit only soften their effect.

**How to carry it out.** Use vacancies, new appointments and replacements first, then voluntary transfers. Pilot in two or three states with good data before wider use.

**PKP stay where they are in the first year.** Moving a single PKP can leave a PTJ office without one. The PKP norm in the other tabs is a longer-term reference.

### How each number is worked out
**Workload index.** For each of 20 tasks: district count ÷ national count × hours per task. Add the 20 results and divide by the total hours. Shares are used because count × hours gives far more hours than staff have, so task counts and hours do not appear to measure the same unit.

**Hours per task.** Midpoints of the template's time bands, so neither end of a band is favoured (5 to 30 minutes is 17.5 minutes). "More than 1 day" has no upper limit and is assumed to be 12 hours.

**Districts without a PTJ.** Sebauh goes to Bintulu, Bukit Mabong to Kapit, and Telang Usan, Subis and Beluru to Miri, as the template states. Their workload moves with them.

**PKP norm (reference).** One per PTJ office first, then each extra where one PKP supervises the most PPKP. The template target is 1 PKP to {span} PPKP, because varied functions need supervision and technical guidance. Current posts cannot meet it.

**The 5% in one column title** is ignored, as the template asks.

### Other tabs
Phase 1 and Phase 2 without limits, and the geography scenario, are for comparison only. The geography factors and remote-district list are assumptions with no measured source.

### Before a final decision
- Confirm what one count means for each task, and the period covered.
- Check Lundu and Kapit, which have identical task counts.
- Collect travel hours by district, or KKM's BIMLTK clinic categories.
- Confirm that headcount matches approved posts, including contract posts.
""")

with tabs[4]:
    st.markdown("A what-if for PPKP redistribution across Malaysia. **The geography factors are illustrative assumptions, "
                "not measured data.** 1.3 means the same work is assumed to take 30% longer.")
    states = list(d.Negeri.unique())
    start = {"Sarawak": 1.4, "Sabah": 1.3, "Pahang": 1.2, "Kelantan": 1.15, "Terengganu": 1.1,
             "Perak": 1.1, "Johor": 1.05, "Kedah": 1.05}
    f = st.data_editor(pd.DataFrame({"State": states, "Factor": [start.get(x, 1.0) for x in states]}),
                       hide_index=True, disabled=["State"], key="geo")
    label = d.Daerah + ", " + d.Negeri
    interior = ["Belaga", "Kapit", "Song", "Marudi", "Lubok Antu", "Julau", "Pakan", "Selangau", "Nabawan", "Tongod",
                "Pitas", "Kinabatangan", "Beluran", "Telupid", "Kalabakan", "Cameron Highlands", "Lipis", "Jerantut",
                "Rompin", "Gua Musang", "Jeli", "Kuala Krai", "Hulu Terengganu", "Hulu Perak", "Mersing", "Sik",
                "Padang Terap", "Langkawi", "Jelebu"]
    remote = st.multiselect("Remote or interior districts (extra allowance)", list(label),
                            default=list(label[d.Daerah.isin(interior)]))
    extra = st.number_input("Extra factor for those districts", 1.0, 2.0, 1.2, 0.05)
    cut = st.slider("Most a district can lose (%)", 0, 50, 10)
    gain = st.slider("Most a district can gain (%)", 0, 150, 30)
    adj = d["Workload %"] * d.Negeri.map(dict(zip(f.State, f.Factor.fillna(1).clip(lower=0.1))))
    now = d["PPKP now"]
    low = np.maximum(floor, np.ceil(now * (1 - cut / 100)))
    high = np.maximum(low, np.floor(now * (1 + gain / 100)))
    total = int(now.sum())
    if low.sum() > total or high.sum() < total:
        st.warning("These limits cannot share out the posts exactly. Allow a larger loss or gain.")
    else:
        lo, hi = 0.0, high.max() / adj[adj > 0].min()
        for _ in range(100):
            k = (lo + hi) / 2
            lo, hi = (k, hi) if np.clip(k * adj, low, high).sum() < total else (lo, k)
        g = d[["Negeri", "Daerah"]].copy()
        g["PPKP now"] = now
        g["Without geography or limits"] = with_floor(d["Workload %"], total, floor)
        g["Scenario"] = whole(np.clip(hi * adj, low, high), total)
        g["Scenario change"] = g["Scenario"] - now
        st.metric("PPKP who would move", f"{int(g['Scenario change'].clip(lower=0).sum()):,}")
        st.dataframe(g.groupby("Negeri", sort=False).sum(numeric_only=True), width="stretch")
        st.dataframe(g, hide_index=True, width="stretch")

with rec:
    st.markdown("Fill each district to the minimum, then adjust **within each state** with small limits. PKP are unchanged in the first year.")
    cut_r = st.number_input("Loss limit (%)", 0, 50, 5)
    gain_r = st.number_input("Gain limit (%)", 0, 150, 10)
    out = d[["Negeri", "Daerah"]].copy()
    out["PPKP now"] = d["PPKP now"]
    out["Recommended"] = d["PPKP now"]
    for name, x in d.groupby("Negeri", sort=False):
        now, idx = x["PPKP now"], x["Workload %"]
        low = np.maximum(floor, np.ceil(now * (1 - cut_r / 100)))
        high = np.maximum(low, np.floor(now * (1 + gain_r / 100)))
        total = int(now.sum())
        if low.sum() > total or high.sum() < total:
            st.warning(f"{name}: these limits cannot share out the posts, so it is left unchanged.")
            continue
        lo, hi = 0.0, high.max() / idx[idx > 0].min()
        for _ in range(100):
            k = (lo + hi) / 2
            lo, hi = (k, hi) if np.clip(k * idx, low, high).sum() < total else (lo, k)
        out.loc[x.index, "Recommended"] = whole(np.clip(hi * idx, low, high), total)
    out["Change"] = out["Recommended"] - out["PPKP now"]
    short = (floor - out["PPKP now"]).clip(lower=0)
    a, b, c = st.columns(3)
    a.metric("PPKP who would move", f"{int(out['Change'].clip(lower=0).sum()):,}")
    b.metric("Districts below minimum now", int((short > 0).sum()))
    c.metric("PPKP needed to fill them", int(short.sum()))
    st.subheader("Step 1: districts to fill first")
    st.dataframe(out[short > 0][["Negeri", "Daerah", "PPKP now"]].assign(Needed=short[short > 0]), hide_index=True, width="stretch")
    st.subheader("Step 2: all districts")
    st.dataframe(out, hide_index=True, width="stretch")
    st.download_button("Download recommended plan (CSV)", out.to_csv(index=False), "recommended_plan.csv")
