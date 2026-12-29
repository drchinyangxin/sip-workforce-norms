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

tabs = st.tabs(["States", "Districts", "Explain a district", "How the norms work"])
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
**Posts are fixed.** The totals are the posts in the data. A gain in one district is a loss in another.

**Minimum of {floor} PPKP per district.** The template answer is six or more, for outbreak response and duty rotation: early investigation, disease and vector control, inspection, enforcement, field logistics, health education and reporting.

**PPKP above the minimum follow workload.** Each district gets an index from 20 tasks. With time-weighting, a district's share of a task counts for more when one unit of that task takes longer. Phase 1 gives every district the minimum, then splits the rest of the state's posts by index. Phase 2 shares all posts by index and lifts any district below the minimum up to it.

**PKP follow the number of PPKP supervised.** Each PTJ office gets one PKP first. Each further PKP goes where one PKP has the most PPKP. The template target is 1 to 25, because the varied functions need supervision and technical guidance. Where posts cannot meet the target, the States tab shows the shortfall.

**Districts without a PTJ.** Sebauh goes to Bintulu, Bukit Mabong to Kapit, and Telang Usan, Subis and Beluru to Miri. The highest-grade PPKP in a district heads its PPKP.

**The 5% in one column title** is ignored, as the template asks.

**Limits**
- Count x hours gives far more hours than staff have, so the index is relative and cannot say how many posts are needed.
- Travel time and geography are not measured, which matters most in Sabah and Sarawak.
- The data period is not stated, and Lundu and Kapit have identical task counts.
- Hours are midpoints of the template's time bands; more than one day is taken as 12 hours.
""")
