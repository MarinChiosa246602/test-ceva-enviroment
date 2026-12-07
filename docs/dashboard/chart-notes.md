# Chart notes

Two lines under every chart of the model-evaluation dashboard. The Streamlit dashboard
(`research/evaluation/eval_dashboard.py`) reads them from this file, and the Tableau build uses the same
text, so change them here only. Keep each note to one sentence per line.

## trend
**What it shows:** Micro F1 per run for the Category and the Subcategory, on the tickets the helper filled (or on all tickets, empty = miss, with the switch).
**If it drops:** Check the run history for the model or rules change of that run, find the class that fell in "Per class", check coverage and the monitoring signals, re-run the previous version to confirm, and tell the analytics translator before shipping the change.

## coverage
**What it shows:** The share of test tickets the helper filled in itself (above its 97% line, not a manual pair, rule and model agree); the agent fills in the rest.
**If it drops:** Check whether the 97% line (threshold) changed in the run history; a higher F1 with lower coverage means the helper abstains more, not that it got better.

## per_class
**What it shows:** Precision, recall and support per class for one run; recall counts an empty field as a miss, precision counts only filled tickets.
**If it drops:** Look at the classes with the most support first, compare their recall with the previous run, and check whether the class was kept manual in this run.

## class_trend
**What it shows:** Precision and recall of one class across the runs on the chosen test set.
**If it drops:** Check the run history for what changed in that run, and look at the agents' labels of that class with the domain lead before retraining.

## monitoring
**What it shows:** The signals that ceva-monitor records per week (volume, Category mix, confidence), compared with a reference period; docs/handover/4_Monitoring.md explains each one.
**If it drops:** Compare the date of the change with the F1 trend; a drift or volume change without a model change points to new kinds of tickets, not to a worse model.

## monitoring_flags
**What it shows:** The limits the chosen week crossed, with the value, the reference, who acts and what they do; ALERT means act this week, WARN means look again if it repeats next week.
**If it drops:** Not a chart: the owner follows the action (check, then relabel, then retrain) and writes in the run history notes what they found.

## monitoring_volume
**What it shows:** The number of tickets created per week (full weeks only).
**If it drops:** Check with the team lead whether it was planned (bol peak or sale, holidays, a mail or TOPdesk outage) before anyone touches the model.

## monitoring_psi
**What it shows:** The population stability index of the Category mix of each week against the reference period; the dashed lines are the warn (0.10) and alert (0.25) limits.
**If it drops:** A rise means the mix moved; open "Share of each Category" to see which Category did it, then check its recall in "Per class".

## monitoring_mix
**What it shows:** The share of each saved Category in each week's tickets.
**If it drops:** A Category that grows or shrinks by 10 points or more is an alert; read 20 of its tickets with the team lead to see whether the request or the label changed.

## monitoring_confidence
**What it shows:** The share of tickets at or above the model's 97% line, its mean confidence, the share the helper leaves to the agent, and the share that is "other" or unseen.
**If it drops:** Less confidence or more tickets for the agent without a model change means new kinds of email; check the threshold line first, because a retrain moves it.

## live_fields
**What it shows:** For the tickets read live from TOPdesk, per field how often the helper proposed a value, and how often it matched the value saved in TOPdesk (right), did not (wrong) or proposed nothing (empty).
**If it drops:** Check the text mode (live or export) and the creation dates first; then compare with the recorded runs, because the live tickets are a different set from the test set.

## history
**What it shows:** Every recorded run with its model, rules and test-set versions, thresholds and the commit of the code that scored it.
**If it drops:** Not a chart: use it to find which change belongs to a dip, and re-run the evaluation after every real change so the history stays complete.
