"""The frozen ruler of the draft benchmark: the sign-off rule of the 9 Nov 2026 run.

The benchmark scores a draft against the message the agent really sent. To find the agent's
ask, scores.reference_ask() drops the greeting, the form lines, the product lines and the
sign-off. After the 9 Nov run the helper got a better sign-off rule (ceva_helper.draft.SIGN_OFF):
a line with only the hidden name "[name]" now counts as a sign-off too. If the benchmark used
the new rule, the answer key would change and the 9 Nov numbers would not come out again.

So the benchmark keeps its own copy of the old rule here, unchanged. The helper's newer rule
still cleans the examples the draft model gets; this copy is only the ruler.
Change it only on purpose, in its own pull request, and run the benchmark again (the results
file then gets a new date). research/tests/test_benchmark_messages.py checks that it has not moved.
"""

import re

# Copied unchanged from notebooks/demo_helper/draft.py on dev (the same since 25 Oct 2026).
# The \b after "\[name\]" never matches a line that is only "[name]": that is the old behaviour
# we keep on purpose.
SIGN_OFF = re.compile(
    r"(?i)^\s*(thanks|thank you|kind regards|regards|best|cheers|met vriendelijke groet|groet|bedankt|\[name\])\b.*$"
)
