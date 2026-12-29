from pathlib import Path
import numpy as np, pandas as pd, streamlit as st
import altair as alt

st.set_page_config(page_title="SIP PKP/PPKP norms", layout="wide")
base = pd.read_csv(Path(__file__).with_name("data.csv"))
TASKS = list(base.columns[8:28])
NUM = ["PKP", "PKP kontrak", "PPKP", "PPKP kontrak"] + TASKS
PARENT = {"Sebauh": "Bintulu", "Bukit Mabong": "Kapit", "Telang Usan": "Miri", "Subis": "Miri", "Beluru": "Miri"}

def read_excel(f):
    """Same layout as the PKD data workbook: A Bil, B Negeri, C Daerah, D Status, G-J posts, K-AD 20 tasks."""
    x = pd.read_excel(f, header=None)
    if x.shape[1] < 30:
        raise ValueError("expected at least 30 columns (A to AD)")
    x = x[pd.to_numeric(x[0], errors="coerce").notna()]
    if x.empty:
        raise ValueError("no district rows found; column A needs the running number (Bil)")
    out = x[[1, 2, 3]].astype(str).apply(lambda c: c.str.strip())
    out.columns = ["Negeri", "Daerah", "Status PTJ"]
    for name, col in zip(NUM, range(6, 30)):
        n = pd.to_numeric(x[col].replace("-", 0).fillna(0), errors="coerce")
        if n.isna().any() or (n < 0).any():
            raise ValueError(f"'{name}' has text or negative values")
        out[name] = n.astype(int)
    if out.duplicated(["Negeri", "Daerah"]).any():
        raise ValueError("a district appears twice")
    out["Beban digabung ke"] = out["Daerah"].map(PARENT).fillna(out["Daerah"])
    missing = set(map(tuple, out[["Negeri", "Beban digabung ke"]].values)) - set(map(tuple, out[["Negeri", "Daerah"]].values))
    if missing:
        raise ValueError(f"parent district missing: {missing}")
    return out.reset_index(drop=True)

st.title("PKP and PPKP distribution norms")
st.caption("Draft for discussion. Current posts only; no PPKP crosses a state line.")
raw, source = base, "built-in data (16/10/2026)"
up = st.file_uploader("Upload updated data (.xlsx, same layout as the PKD data workbook, first sheet)", type="xlsx")
if up is not None:
    try:
        raw, source = read_excel(up), up.name
    except Exception as e:
        st.error(f"Could not use {up.name}: {e}. Showing the built-in data instead.")
st.info(f"Showing: {source}. An upload lasts for this session only.")
HOURS = np.array([6,3,6,3,6,17.5/60,12,3,3,3,12,1.25,12,6,6,3,6,3,3,6])
with st.sidebar:
    floor = st.number_input("Minimum PPKP per district", 0, 10, 6)
    cut = st.number_input("Phase 2 loss limit (%)", 0, 50, 5)
    gain = st.number_input("Phase 2 gain limit (%)", 0, 100, 10)
    vac = st.number_input("Sarawak posts to fill from vacancies", 0, 50, 0, help="Only enter posts confirmed as available")

raw["PPKP now"] = raw["PPKP"] + raw["PPKP kontrak"]
raw["PKP now"] = raw["PKP"] + raw["PKP kontrak"]
key = ["Negeri", "Beban digabung ke"]
work = raw.groupby(key, sort=False)[TASKS].sum()
own = raw[raw.Daerah == raw["Beban digabung ke"]].set_index(key)
d = own[["Status PTJ", "PPKP now", "PKP now"]].join(work).reset_index().rename(columns={key[1]: "Daerah"})
W = d[TASKS].to_numpy(float)
part = W / W.sum(0) * HOURS
d["Workload %"] = part.sum(1) / HOURS.sum() * 100

def whole(q, total):
    base = np.floor(q + 1e-9).astype(int)
    base.loc[(q - base).sort_values(ascending=False).index[:total - base.sum()]] += 1
    return base

# Phase 2 target: within each state, by workload, inside the limits
d["Phase 2"] = d["PPKP now"]
for name, x in d.groupby("Negeri", sort=False):
    now, idx = x["PPKP now"], x["Workload %"]
    total = int(now.sum()) + (vac if name == "Sarawak" else 0)
    # A district at or below its workload share of posts never loses. If the minimum then
    # cannot be filled, raise that state's loss limit 1% at a time until it can.
    for limit in range(cut, 101):
        low = np.maximum(floor, np.ceil(now * (1 - limit / 100)))
        low = low.where(idx / idx.sum() < now / now.sum(), np.maximum(low, now))
        if low.sum() <= total:
            break
    if limit > cut:
        st.info(f"{name}: loss limit raised from {cut}% to {limit}% so every district reaches the minimum and protected districts lose nothing.")
    high = np.maximum(low, np.floor(now * (1 + gain / 100)))
    if low.sum() > total or high.sum() < total:
        st.warning(f"{name}: these limits cannot share out the posts, so Phase 2 leaves it unchanged.")
        continue
    lo, hi = 0.0, high.max() / idx[idx > 0].min()
    for _ in range(100):
        k = (lo + hi) / 2
        lo, hi = (k, hi) if np.clip(k * idx, low, high).sum() < total else (lo, k)
    d.loc[x.index, "Phase 2"] = whole(np.clip(hi * idx, low, high), total)

# Phase 1: fill to the minimum, taking from the same state's districts furthest above Phase 2
d["Phase 1"] = d["PPKP now"]
pool = vac  # vacancies go to Sarawak districts below the minimum first
for i in d.index[d["PPKP now"] < floor]:
    if d.at[i, "Negeri"] == "Sarawak":
        use = min(pool, floor - d.at[i, "Phase 1"])
        d.at[i, "Phase 1"] += use
        pool -= use
    while d.at[i, "Phase 1"] < floor:
        spare = (d["Phase 1"] - d["Phase 2"])[(d.Negeri == d.at[i, "Negeri"]) & (d["Phase 1"] > floor)]
        if spare.empty or spare.max() <= 0:
            break
        d.at[spare.idxmax(), "Phase 1"] -= 1
        d.at[i, "Phase 1"] += 1
d["Phase 1 change"] = d["Phase 1"] - d["PPKP now"]
d["Phase 2 change"] = d["Phase 2"] - d["Phase 1"]
d["Total change"] = d["Phase 2"] - d["PPKP now"]
moved = lambda c: int(d[c].clip(lower=0).sum())
def table(x):
    st.dataframe(x, hide_index=True, width="stretch")

t_data, t_norm, t_p1, t_p2, t_chg, t_vis = st.tabs(["Data", "Norms", "Phase 1", "Phase 2", "Changes", "Visuals"])

with t_data:
    a, b, c = st.columns(3)
    a.metric("PPKP posts", f"{int(d['PPKP now'].sum()):,}")
    b.metric("PKP posts", int(d["PKP now"].sum()))
    c.metric("Districts", len(d))
    st.subheader("Current posts")
    table(raw[["Negeri", "Daerah", "Status PTJ", "PKP", "PKP kontrak", "PPKP", "PPKP kontrak"]])
    st.subheader("Task counts")
    table(raw[["Negeri", "Daerah"] + TASKS])
    st.subheader("Template answers (30/11/2026)")
    table(pd.DataFrame({"Question": ["Minimum PPKP per district", "PPKP per PKP", "Districts without PTJ",
                                     "5% in one column title", "Who does the 20 tasks"],
                        "Answer": ["6 or more", "25", "Under PKB Bintulu, Kapit or Miri", "Ignore it", "Both PKP and PPKP"]}))

with t_norm:
    st.markdown(f"""
**1. At least {floor} PPKP per district.** The template answer is six or more, for outbreak response and duty rotation: early investigation, disease and vector control, inspection, enforcement, field logistics, health education and reporting.

**2. PPKP follow workload within each state.** For each task, a district's count is divided by the national count and multiplied by the hours per task. The 20 results are added and divided by total hours. Shares are used because count × hours gives far more hours than staff have.

**3. Changes are limited to {cut}% loss and {gain}% gain.** This is a management decision to keep services running in the first year, not an official standard. Review it after 12 months.

**Protection rule:** a district whose share of state workload is at least its share of state posts does not lose any. Only districts with more posts than their workload suggests can give them up. The minimum also comes first: where a state cannot meet both at {cut}%, its loss limit is raised just enough, and the app says so. With today's data this is Sarawak (7%): four districts need 15 officers, but at 5% the districts with surplus can release only 12. Filling 3 posts from vacancies (sidebar) would keep Sarawak at 5%.

**4. State totals do not change.** This avoids large transfers between states, and no state geography factor is needed. Travel within a state is not measured.

**5. PKP to PPKP is 1 to 25.** The template reason is that varied functions need supervision and technical guidance. Current posts cannot meet it, so PKP stay where they are and the gap is shown below.

**6. Districts without a PTJ** (Sebauh, Bukit Mabong, Telang Usan, Subis, Beluru) have their workload counted under their parent PKB.
""")
    p = d.groupby("Negeri", sort=False)[["PPKP now", "PKP now"]].sum()
    p["PKP needed"] = np.ceil(p["PPKP now"] / 25).astype(int)
    p["PKP short"] = (p["PKP needed"] - p["PKP now"]).clip(lower=0)
    st.dataframe(p, width="stretch")
    st.subheader("Hours per task")
    table(pd.DataFrame({"Task": TASKS, "Hours": HOURS.round(2)}))
    st.caption("Midpoints of the template's time bands; more than 1 day is assumed to be 12 hours.")

with t_p1:
    st.write("Fill districts below the minimum first. Officers come from districts in the same state that are furthest above their Phase 2 figure. Use vacancies and voluntary transfers first.")
    st.metric("PPKP who would move", moved("Phase 1 change"))
    table(d[d["Phase 1 change"] != 0][["Negeri", "Daerah", "PPKP now", "Phase 1", "Phase 1 change"]])

with t_p2:
    st.write(f"After Phase 1, adjust within each state by workload. Limits of {cut}% loss and {gain}% gain are measured from today's posts.")
    st.metric("Further PPKP who would move", moved("Phase 2 change"))
    table(d[d["Phase 2 change"] != 0][["Negeri", "Daerah", "Phase 1", "Phase 2", "Phase 2 change"]])

with t_chg:
    cols = ["PPKP now", "Phase 1", "Phase 2", "Total change"]
    st.metric("PPKP who would move in total", moved("Total change"))
    st.subheader("By state")
    st.dataframe(d.groupby("Negeri", sort=False)[cols].sum(), width="stretch")
    st.subheader("By district")
    out = d[["Negeri", "Daerah", "Workload %"] + cols]
    table(out)
    st.download_button("Download (CSV)", out.to_csv(index=False), "changes.csv")
    st.subheader("Explain a district")
    s = st.selectbox("State", list(d.Negeri.unique()))
    n = st.selectbox("District", list(d[d.Negeri == s].Daerah))
    i = d.index[(d.Negeri == s) & (d.Daerah == n)][0]
    share = d.at[i, "Workload %"] / d.loc[d.Negeri == s, "Workload %"].sum()
    st.write(f"{n} carries {share:.1%} of {s}'s weighted workload. PPKP: {d.at[i,'PPKP now']} now, "
             f"{d.at[i,'Phase 1']} after Phase 1, {d.at[i,'Phase 2']} after Phase 2.")
    st.bar_chart(pd.Series(part[i] / part[i].sum() * 100, index=TASKS, name="% of district workload"), horizontal=True)

    st.subheader("How the workload % is calculated")
    st.latex(r"\text{Workload \%}=\frac{\sum_{t=1}^{20}\left(\frac{\text{district count}_t}{\text{national count}_t}\times\text{hours}_t\right)}{\sum_{t=1}^{20}\text{hours}_t}\times100")
    st.markdown("""
- **Share of each task:** counts differ hugely between tasks, so each district is compared with the national total for the same task.
- **Weighted by hours:** a share of a longer task counts for more. Hours are midpoints of the template's time bands (more than 1 day is assumed to be 12).
- **Divided by total hours:** all districts together add up to 100%.
- **Used within the state:** district % ÷ state %, then the minimum and the loss and gain limits apply, so the final share of posts can differ.
""")
    calc = pd.DataFrame({"Task": TASKS, "District count": W[i], "National count": W.sum(0),
                         "Share %": W[i] / W.sum(0) * 100, "Hours": HOURS, "Share x hours": part[i]})
    table(calc.round(3))
    st.write(f"**{n}:** {part[i].sum():.3f} ÷ {HOURS.sum():.2f} × 100 = **{d.at[i,'Workload %']:.3f}%** of national workload. "
             f"{s} totals {d.loc[d.Negeri == s, 'Workload %'].sum():.3f}%, so {n} has {share:.1%} of the state's workload.")

with t_vis:
    after = st.radio("Compare today with", ["Phase 1", "Phase 2"], index=1, horizontal=True)
    names = list(d.Negeri.unique())
    v = d.copy()
    tot = v.groupby("Negeri")[["Workload %", "PPKP now"]].transform("sum")
    v["Workload share %"] = (v["Workload %"] / tot["Workload %"] * 100).round(1)
    v["Post share %"] = (v["PPKP now"] / tot["PPKP now"] * 100).round(1)
    v["Change"] = v[after] - v["PPKP now"]
    v["Change %"] = (v["Change"] / v["PPKP now"].where(v["PPKP now"] > 0) * 100).round(1)
    v["Result"] = np.select([v.Change > 0, v.Change < 0], ["Gains", "Loses"], "No change")
    green_red = alt.Scale(domain=["Gains", "Loses", "No change"], range=["#1b7f5a", "#c0504d", "#a6a6a6"])
    whole_axis = alt.Axis(tickMinStep=1, format="d")
    pick = lambda key: st.selectbox("State", names, index=names.index("Selangor") if "Selangor" in names else 0, key=key)

    st.subheader("1. Today: do posts match workload?")
    st.markdown("Each dot is a district. **Across** is its share of the state's workload, **up** is its share of the state's PPKP. "
                "On the dashed line the two match. **Below** the line: short of officers. **Above**: more than workload suggests.")
    s1 = pick("c1")
    x = v[v.Negeri == s1]
    top = float(max(x["Workload share %"].max(), x["Post share %"].max()))
    line = alt.Chart(pd.DataFrame({"x": [0, top], "y": [0, top]})).mark_line(strokeDash=[4, 4], color="grey").encode(x="x:Q", y="y:Q")
    dots = alt.Chart(x).mark_circle(size=100).encode(
        x=alt.X("Workload share %:Q"), y=alt.Y("Post share %:Q"), color=alt.Color("Result:N", scale=green_red),
        tooltip=["Daerah", "Workload share %", "Post share %", "PPKP now", after])
    st.altair_chart((line + dots).interactive(), width="stretch")

    st.subheader("2. How many posts move in each state?")
    st.markdown("**Posts moved** is the number that leave some districts and go to others in the same state, "
                "so what is gained always equals what is lost.")
    g = v.groupby("Negeri", sort=False).agg(Districts=("Daerah", "size"), Moved=("Change", lambda c: int(c.clip(lower=0).sum())),
                                            Gaining=("Change", lambda c: int((c > 0).sum())), Losing=("Change", lambda c: int((c < 0).sum()))).reset_index()
    g["Note"] = np.select([g.Districts == 1, g.Moved == 0], ["Only one district, nothing to move between", "No change in this phase"], "")
    st.altair_chart(alt.Chart(g).mark_bar().encode(x=alt.X("Moved:Q", title="Posts moved", axis=whole_axis),
                    y=alt.Y("Negeri:N", sort="-x", title=None), tooltip=list(g.columns)), width="stretch")
    st.dataframe(g, hide_index=True, width="stretch")

    st.subheader("3. Which districts gain or lose?")
    st.markdown("Gains and losses are shown separately, largest first. Hover for today's and the new figure.")
    a, b, c = st.columns(3)
    f = a.multiselect("States (empty means all)", names)
    unit = b.radio("Measure", ["PPKP", "%"])
    n_top = c.slider("Districts to show in each chart", 5, 50, 15)
    col = "Change" if unit == "PPKP" else "Change %"
    x = v[v.Negeri.isin(f)] if f else v
    for title, part_x, colr, order in (("Gains", x[x.Change > 0], "#1b7f5a", "-x"), ("Losses", x[x.Change < 0], "#c0504d", "x")):
        st.markdown(f"**{title}** ({len(part_x)} districts)")
        if part_x.empty:
            st.write("None for this choice.")
            continue
        m = part_x.sort_values(col, ascending=title == "Losses").head(n_top)
        st.altair_chart(alt.Chart(m).mark_bar(color=colr).encode(
            x=alt.X(f"{col}:Q", title=f"Change ({unit})", axis=whole_axis if unit == "PPKP" else alt.Axis()),
            y=alt.Y("Daerah:N", sort=order, title=None), tooltip=["Negeri", "Daerah", "PPKP now", after, "Change", "Change %"]
        ).properties(height=max(100, 22 * len(m))), width="stretch")

    st.subheader("4. Today and after, side by side")
    st.markdown("Two bars per district: PPKP today and after the chosen phase.")
    x = v[v.Negeri == pick("c4")]
    stages = ["PPKP now", after]
    long = x.melt(["Daerah"], stages, "Stage", "PPKP")
    st.altair_chart(alt.Chart(long).mark_bar().encode(
        x=alt.X("Daerah:N", title=None), xOffset=alt.XOffset("Stage:N", sort=stages), y="PPKP:Q",
        color=alt.Color("Stage:N", sort=stages), tooltip=["Daerah", "Stage", "PPKP"]), width="stretch")

    st.subheader("5. Does it help?")
    st.markdown("**Posts still in the wrong place** is how many officers would have to move for every district's share of posts "
                "to equal its share of workload (ignoring the minimum and limits). **Lower is better.**")
    ideal = v["Workload %"] / tot["Workload %"] * tot["PPKP now"]
    gaps = [int(round((v[k] - ideal).abs().sum() / 2)) for k in ["PPKP now", "Phase 1", "Phase 2"]]
    for box, label, val in zip(st.columns(3), ["Today", "After Phase 1", "After Phase 2"], gaps):
        box.metric(label, val, None if label == "Today" else val - gaps[0], delta_color="inverse")
