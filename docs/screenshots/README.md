# Screenshots

There are no images in this repository.

The product is a set of server-side processes, and its only interface is a
page that a browser loads over HTTP from the listener. The page is rendered
from the `REALTIME_TEMPLATE` string in `statsd-listener/listener.py`, and it
changes with the traffic: the numbers in the table move while the load
generator runs. A screenshot of it would be a picture of one moment with six
rows, and it would be stale the moment it was taken.

The same page is available to anyone who runs the demo:

| What it shows | Where it is |
| --- | --- |
| The metric table, the refresh control and the empty state | `http://127.0.0.1:5051` |
| The same values as JSON | `http://127.0.0.1:5051/api/latest` |

If a picture is ever needed, it belongs here, and the README would point at
it with a relative path:

```markdown
![The metric table](docs/screenshots/metrics-table.png)
```

The page itself is described in [../../DESIGN.md](../../DESIGN.md), which
records the colours, the type and the spacing the stylesheet uses.
