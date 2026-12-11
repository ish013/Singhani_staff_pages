from common import run_page
run_page("Production", "🏭", "prod", {"prod"}, lambda D: 260 + 46 * len(D["days"]))
