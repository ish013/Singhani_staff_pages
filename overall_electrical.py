from common import run_page
run_page("Overall & Electrical", "🏗️", "overall", {"overall"}, lambda D: 1100 + 5 * 36 * len(D["days"]))
