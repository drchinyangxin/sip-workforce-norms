from pathlib import Path
import numpy as np, pandas as pd, streamlit as st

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
t_data, t_norm, t_p1, t_p2, t_chg = st.tabs(["Data", "Norms", "Phase 1", "Phase 2", "Changes"])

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
