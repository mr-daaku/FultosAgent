---
name: calculator-basic
triggers: [calculator, calc, calculate, multiply, calculation]
apps: [calculatorapp.exe, calculator.exe]
verified: false
---
## Steps
1. Open Calculator using windows.open_app and verify its foreground title.
2. Clear with Esc. For 12 × 7, call keyboard.press_key separately for 1, 2, multiply, 7, enter. Use calculator buttons if keys fail.
3. Inspect CalculatorResults in windows.ui_tree with title_contains="Calculator", depth=8. Confirm and report its displayed value.
## Pitfalls
- Do not report a computed guess. Read the result from Calculator.
- Multiplication uses the multiply key or the visible Multiply button.
