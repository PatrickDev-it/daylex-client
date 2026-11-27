# Reusable modules

Each folder owns an independently installable package. The server consumes its public API.
`bounded_planner` supplies the typed planning boundary and optional SDK transports.

```check
python -m unittest discover -s bounded_planner/tests -t bounded_planner
```
