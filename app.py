from pathlib import Path
import numpy as np, pandas as pd, streamlit as st
import altair as alt

st.set_page_config(page_title="SIP PKP/PPKP norms", layout="wide")
raw = pd.read_csv(Path(__file__).with_name("data.csv"))
TASKS = list(raw.columns[8:28])
HOURS = np.array([6,3,6,3,6,17.5/60,12,3,3,3,12,1.25,12,6,6,3,6,3,3,6])
with st.sidebar:
    floor = st.number_input("Minimum PPKP per district", 0, 10, 6)
    cut = st.number_input("Phase 2 loss limit (%)", 0, 50, 5)
    gain = st.number_input("Phase 2 gain limit (%)", 0, 100, 10)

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
    low = np.maximum(floor, np.ceil(now * (1 - cut / 100)))
    high = np.maximum(low, np.floor(now * (1 + gain / 100)))
    total = int(now.sum())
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
for i in d.index[d["PPKP now"] < floor]:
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

st.title("PKP and PPKP distribution norms")
st.caption("Draft for discussion. Current posts only; no PPKP crosses a state line.")
t_data, t_norm, t_p1, t_p2, t_chg, t_vis = st.tabs(["Data", "Norms", "Phase 1", "Phase 2", "Changes", "Visuals"])

with t_data:
    a, b, c = st.columns(3)
    a.metric("PPKP posts", f"{int(d['PPKP now'].sum()):,}")
    b.metric("PKP posts", int(d["PKP now"].sum()))
    c.metric("Districts", len(d))
    st.subheader("Current posts (16/10/2026 data)")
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
    a, b = st.columns(2)
    one = a.selectbox("State", ["All states"] + list(d.Negeri.unique()))
    after = b.radio("Compare today with", ["Phase 1", "Phase 2"], index=1, horizontal=True)
    v = d.copy()
    in_state = v.groupby("Negeri")[["Workload %", "PPKP now", after]].transform("sum")
    v["Share of state workload %"] = v["Workload %"] / in_state["Workload %"] * 100
    v["Share of state posts today %"] = v["PPKP now"] / in_state["PPKP now"] * 100
    v["Change (PPKP)"] = v[after] - v["PPKP now"]
    v["Change (%)"] = (v["Change (PPKP)"] / v["PPKP now"].where(v["PPKP now"] > 0) * 100).round(1)
    v["Result"] = np.select([v["Change (PPKP)"] > 0, v["Change (PPKP)"] < 0], ["Gains", "Loses"], "No change")
    ideal = v["Share of state workload %"] / 100 * in_state["PPKP now"]
    if one != "All states":
        v = v[v.Negeri == one]
    colour = alt.Color("Result:N", scale=alt.Scale(domain=["Gains", "Loses", "No change"], range=["#1b7f5a", "#c0504d", "#a6a6a6"]))

    st.subheader("1. Today: does each district's share of posts match its share of workload?")
    top = float(max(v["Share of state workload %"].max(), v["Share of state posts today %"].max()))
    line = alt.Chart(pd.DataFrame({"x": [0, top], "y": [0, top]})).mark_line(strokeDash=[4, 4], color="grey").encode(x="x:Q", y="y:Q")
    dots = alt.Chart(v).mark_circle(size=80).encode(
        x=alt.X("Share of state workload %:Q"), y=alt.Y("Share of state posts today %:Q"), color=colour,
        tooltip=["Negeri", "Daerah", "Share of state workload %", "Share of state posts today %", "PPKP now", after])
    st.altair_chart((line + dots).interactive(), width="stretch")
    st.caption("On the line: posts match workload. Below it: fewer posts than workload suggests. Above it: more. Colour shows what changes.")

    st.subheader("2. What changes, state by state")
    g = d.assign(Gained=(d[after] - d["PPKP now"]).clip(lower=0), Lost=(d[after] - d["PPKP now"]).clip(upper=0))
    g = g.groupby("Negeri", as_index=False)[["Gained", "Lost"]].sum().melt("Negeri", var_name="Direction", value_name="PPKP")
    st.altair_chart(alt.Chart(g).mark_bar().encode(
        x=alt.X("PPKP:Q", axis=alt.Axis(tickMinStep=1, format="d")), y=alt.Y("Negeri:N", title=None),
        color=alt.Color("Direction:N", scale=alt.Scale(domain=["Gained", "Lost"], range=["#1b7f5a", "#c0504d"])),
        tooltip=["Negeri", "Direction", "PPKP"]), width="stretch")
    st.caption("Gains and losses inside each state cancel out. All states are shown here.")

    st.subheader("3. Which districts change")
    unit = st.radio("Show change as", ["Change (PPKP)", "Change (%)"], horizontal=True)
    m = v[v["Change (PPKP)"] != 0]
    if m.empty:
        st.info("No district changes here. Phase 1 only affects states with a district below the minimum.")
    else:
        axis = alt.Axis(tickMinStep=1, format="d") if unit == "Change (PPKP)" else alt.Axis()
        st.altair_chart(alt.Chart(m).mark_bar().encode(
            x=alt.X(f"{unit}:Q", axis=axis), y=alt.Y("Daerah:N", sort="-x", title=None), color=colour,
            tooltip=["Negeri", "Daerah", "PPKP now", after, "Change (PPKP)", "Change (%)"]
        ).properties(height=max(150, 20 * len(m))), width="stretch")

    st.subheader("4. Before and after")
    if one == "All states":
        st.info("Choose a state at the top to compare its districts.")
    else:
        long = v.melt(["Daerah"], ["PPKP now", after], "Stage", "PPKP")
        st.altair_chart(alt.Chart(long).mark_bar().encode(
            x=alt.X("Daerah:N", title=None), xOffset=alt.XOffset("Stage:N", sort=["PPKP now", after]),
            y="PPKP:Q", color=alt.Color("Stage:N", sort=["PPKP now", after]), tooltip=["Daerah", "Stage", "PPKP"]), width="stretch")

    st.subheader("5. Result: how many posts are still mismatched?")
    gap = pd.DataFrame({"Stage": ["Today", "Phase 1", "Phase 2"],
                        "Mismatched PPKP": [round((d[k] - ideal)[v.index].abs().sum() / 2) for k in ["PPKP now", "Phase 1", "Phase 2"]]})
    bars = alt.Chart(gap).encode(x=alt.X("Stage:N", sort=None, title=None), y="Mismatched PPKP:Q")
    st.altair_chart(bars.mark_bar() + bars.mark_text(dy=-8).encode(text="Mismatched PPKP:Q"), width="stretch")
    st.caption("Total posts and workload stay the same. This counts posts that sit in a different district from where a pure workload split would put them. Lower is better.")
