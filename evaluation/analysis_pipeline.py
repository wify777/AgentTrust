"""Audit-backed analysis entry point. Raw failures are never scored as refusals.

Run from the repository root: python -m evaluation.analysis_pipeline
"""
from evaluation.audit_dataset import main

if __name__ == '__main__':
    main()
