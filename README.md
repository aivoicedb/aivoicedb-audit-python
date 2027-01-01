# aivoicedb-audit

Find old ElevenLabs voice IDs in your code before they stop working.

ElevenLabs Default voices such as Sarah, Brian and George had a **December 31, 2026** expiry date, and ElevenLabs says they can stop at any time in 2027. Older ones such as Rachel and Josh were removed earlier, and their IDs now return a different voice with no error. This tool finds 54 of these IDs and shows what to use instead.

It runs offline, has no dependencies and needs no API key.

## Use it

```bash
uvx aivoicedb-audit .
```

Or install it with `pip install aivoicedb-audit`.

```text
app/tts.py:12:13 Sarah EXAVITQu4vr4xnSDxMaL had a December 31, 2026 expiry date. Use Talia OZ0L6eISlOejga3XjDFt
app/tts.py:19:13 Rachel 21m00Tcm4TlvDq8ikWAM already returns a different voice, Janet. Choose one yourself
2 files scanned, 2 old IDs found
The replacements are Voice Library voices, which need a paid ElevenLabs plan over the API.
Listen before you switch. How to fix each one:
  Sarah     https://aivoicedb.com/replace/sarah?src=py-report
  Rachel    https://aivoicedb.com/fix/21m00Tcm4TlvDq8ikWAM?src=py-report
```

Opening a link is optional. The fixed `?src=py-report` tag tells us the visit came from this tool. Links never contain your file names or code.

| Command | What it does |
| --- | --- |
| `aivoicedb-audit .` | List old IDs in this folder |
| `aivoicedb-audit . --json` | The same, as JSON |
| `aivoicedb-audit . --fix --dry-run` | Show what would change, write nothing |
| `aivoicedb-audit . --fix` | Replace expiring IDs in place |

It exits with 0 when nothing is left to do, 1 when IDs need attention and 2 on an error, so it can run in CI.

## Other providers

It also lists OpenAI, Cartesia and Retell speech models and voices with a shutdown date, such as `tts-1` (January 6, 2027), `gpt-realtime` (January 20, 2027) and OpenAI voices in Retell (January 25, 2027). Each line gives the date, what to move to and the vendor's notice.

Only a whole quoted value, or the value of an `.env` or YAML line, counts. `--fix` never changes these, and they do not change the exit code unless you add `--strict`.

## Check every commit

Add this to `.pre-commit-config.yaml` to block commits while old IDs remain:

```yaml
repos:
  - repo: https://github.com/aivoicedb/aivoicedb-audit-python
    rev: v0.2.1
    hooks:
      - id: aivoicedb-audit
```

It checks the whole project, not only the changed files, and changes nothing. For GitHub Actions, there is [dec31-audit-action](https://github.com/aivoicedb/dec31-audit-action).

## Before you use `--fix`

- Commit first. It replaces every match, including ones in comments and tests.
- The replacements are different speakers. Listen to them first.
- The replacements are Voice Library voices, which need a paid ElevenLabs plan over the API. A Free key gets a 402 `paid_plan_required` error.
- Do not run it on Retell exports. Retell gives each voice its own ID.
- Callum's replacement is a Voice Library voice with the same name from a different publisher. The ID in ElevenLabs' own table returns `voice_not_found`.
- Adam, Bella and the older rerouted voices are left alone, because ElevenLabs lists no replacement for them or already sends a different voice.

It skips links, binary files, files that are not UTF-8 (such as UTF-16 files from Windows PowerShell), files over 2 MB, and folders such as `node_modules` and `.venv`. It only finds IDs written out in full.

## Use it from Python

```python
from aivoicedb_audit import lookup, pick_voice

lookup("EXAVITQu4vr4xnSDxMaL")["replacement_id"]  # 'OZ0L6eISlOejga3XjDFt'
lookup("anything-else")  # None

voice = pick_voice("ai-receptionist")
voice["voice_id"], voice["words_per_minute"]  # ('egdQA558M1sKeWXK6DIf', 206)
```

`lookup` gives the replacement ElevenLabs lists, except for Callum (see above). For an older voice that ElevenLabs already reroutes, `replacement_id` is `None` and `now_returns` names the voice you get today.

`pick_voice` is different. It returns a voice from our own catalog, which we promote and may earn rewards from. Marcus, Tim Hook and Colby use 2x credits on ElevenLabs, though this can vary by plan, and we earn more when you use them. These voices need a paid ElevenLabs plan over the API too. Choose from `ai-receptionist`, `audiobook`, `explainer`, `history`, `horror`, `shorts`, `sleep-story` or `true-crime`.

## Who makes this

AIVoiceDB is independent and not affiliated with ElevenLabs. It creates and promotes some catalog voices and may earn rewards when you use those voices.

There is an npm version too: `npx aivoicedb-audit .`. See the [live status and replacement table](https://aivoicedb.com/dec-31), [what older IDs return today](https://aivoicedb.com/legacy-voices) and [how to fix `voice_not_found` by framework](https://aivoicedb.com/errors).

MIT license.
