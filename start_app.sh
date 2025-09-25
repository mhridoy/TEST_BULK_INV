#!/bin/bash
# Startup script for Invoice Generator with proper WeasyPrint support

export DYLD_LIBRARY_PATH="/opt/homebrew/lib:$DYLD_LIBRARY_PATH"
streamlit run app.py