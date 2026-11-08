"""
ShiokMart AI Agent — Q&A and returns assistant for local snacks e-commerce.

This package provides a RAG-based agent that:
- Answers product questions from scanned labels (OCR)
- Checks order/refund status from MySQL database
- Applies returns policy correctly
- Surfaces refunds exceeding order value
- Reconciles duplicate SKUs

Entry points:
  - streamlit_app.py: User-facing Streamlit interface
  - scripts/: Setup and utility tools
  - tests/: Test suite and golden test cases
"""

__version__ = "0.2.0"  # Week 2: sandbox-with-mysql merge
