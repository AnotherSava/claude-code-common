# Finding unused names in Python

Ruff reports unused imports and local variables. It says nothing about a module constant, function or dataclass field that nothing reads. Three tools claim to; vulture was the one worth running.

Measured on 2026-12-27 on a project of 124 modules and 106 test files, with 14 fields known to be written and never read:

| Tool | Time | Findings | Of the 14 dead fields |
|---|---|---|---|
| vulture 2.16, `--min-confidence 60` | 3 s, tests included | 52 | all 14 among them |
| deadcode 2.7.0 | 5 s, tests included | 77 | all 14 among them, with more false findings: `ctypes` attributes, and every constant read only inside a method it takes for dead (`do_GET`) |
| Skylos 5.13.0 | 192 s, without the tests | 3 | none |

## What vulture gets wrong

- **Reported, though used:** a field only a web page's JavaScript or a saved JSON file reads (`asdict`), a key reached as `row["name"]`, and a method the standard library calls (`do_GET`, `log_message`).
- **Not reported, though dead:** a constant or dataclass field with a leading underscore (functions, classes and `self._name` attributes with one are reported), a name spelled like any other name in use (vulture matches by spelling alone), and a constant assigned twice whose second value is read.

Leave the confidence at 60. Vulture gives constants and fields that level, so a higher minimum hides them all.

## Making it a check

A hand-kept whitelist grows with every new field a page reads. A short script around `vulture.Vulture` does better: `scavenge` the folders, then drop a finding whose name is a property in the HTML or JavaScript, or a string constant in the Python source. In the measured project that left 15 names to list by hand and still caught 13 of the 14 dead fields; the miss was a field whose name was also a common quoted word.

- **Private constants:** collect module-level `_NAME` assignments with `ast` and report those missing from the `Vulture` object's `used_names`.
- **Code only the tests use:** run once with the tests and once without. A name only the second run reports is production code kept for tests.
- **Fixtures:** pass `ignore_decorators=["@pytest.fixture*"]`.
