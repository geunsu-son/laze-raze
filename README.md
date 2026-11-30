# Laze/Raze

A local vanilla HTML/CSS/JavaScript planner with Daily, Weekly, Monthly, and Component views. Laze and Raze themes share the same editable planner data.

## Run

Start the standard-library Python server:

```powershell
C:\Python313\python.exe server.py
```

Open `http://127.0.0.1:8789` or, on a reachable Tailscale device, `http://100.127.207.108:8789`.

## Review

Use the header to navigate dates, switch views and themes, or select **샘플 초기화** to restore the example data. Daily includes a timeblock schedule, list/board tasks, today's routines, and a journal. Weekly includes a seven-day calendar, routine grid, and review note. Monthly includes a calendar, day detail dialog, and routine grid. Components is the interactive design gallery.

Planner data is stored in `localStorage` under `laze-raze-v1`.
