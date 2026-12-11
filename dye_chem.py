from common import run_page
run_page("Dye & Chem Cost", "🧪", "cost", {"cost"},
         lambda D: min(380 + 120 * max(1, sum(1 for x in D["lots"] if x["d"] == D["days"][-1])), 6000))
