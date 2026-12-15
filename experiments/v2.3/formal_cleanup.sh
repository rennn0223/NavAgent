#!/bin/bash
# Remove the experiment login notice, its ~/.bashrc hook and the lock file (round 11; run after the formal round).
rm -f "$HOME/.navagent_experiment_notice" "$HOME/navagent_experiment.lock"
sed -i '/# >>> navagent experiment notice/,/# <<< navagent experiment notice <<</d' "$HOME/.bashrc"
echo "cleanup done"
