# Offline demo

This demonstration uses **synthetic fixtures**, not live prices or guaranteed
marketplace availability. No network requests are made.

It illustrates:

1. An offline installation report without secrets or local paths.
2. Two sample priced offers.
3. A partial reference whose price/title are unavailable.
4. An explicit warning rather than an invented value.

## Run it

After installing this checkout:

```bash
extsearch doctor
python examples/demo.py
```

The sample offers carry `[sample]` labels and IDs such as `olx:demo-1`.
They are not valid marketplace product IDs.

## Replay the terminal presentation

Download [demo.cast](demo.cast) and play it with asciinema:

```bash
asciinema play docs/demo.cast
```

The presentation contains actual output captured from the offline commands.
Its 25-second timeline is deliberately paced for readability, **not a measured
response-time benchmark**. Package versions in the recording describe the
recording environment only.

To generate a new recording, use a new output filename (existing files are not
overwritten):

```bash
python tools/record_demo.py --output docs/demo-new.cast
```

For a real network request, separately run:

```bash
extsearch search esp32 --where rozetka --limit 3 --json
```

This may return partial results or errors. It is not executed by the offline demo.
