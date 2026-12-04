"""The roles of the pipeline. Each does one job and hands its result to the next through a shared Context (base.py):

    reader -> structurer -> writer -> reviewer -> evaluator -> reporter

pipeline.py runs them in order. Only the structurer can use AI (Claude), and only when asked (--llm cached|api|cli|auto)."""
