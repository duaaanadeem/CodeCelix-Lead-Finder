# Detection Test Lab

The deterministic fixture matrix in `test_detection_lab.py` covers seeded chatbot script signatures, WhatsApp automation markers, negative chatbot cases, WhatsApp link/number parsing, robots rules, URL safety, and same-origin multi-page crawl limits.

Run it from the backend directory with:

```powershell
python -m pytest tests\detection_lab -q
```
