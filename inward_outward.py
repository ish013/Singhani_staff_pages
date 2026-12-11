from common import run_page
run_page("Inward / Outward", "📦", "io", {"io"}, lambda D: 420 + 2 * 36 * len(D["days"]))
