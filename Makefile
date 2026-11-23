PYTHON ?= .venv/bin/python

.PHONY: check test doctor plan
check:
	$(PYTHON) scripts/check_project.py
	$(PYTHON) -m unittest discover -s tests -v

test:
	$(PYTHON) -m unittest discover -s tests -v

doctor:
	$(PYTHON) scripts/check_project.py

plan:
	$(PYTHON) -m evaluation.run_experiments --model openai/gpt-oss-20b --provider groq --benchmark benchmark/pilot_v4.1.json --repetitions 1 --dry-run
