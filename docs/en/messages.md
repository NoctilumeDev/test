# Exchange requests and results in JSON

[简体中文](../zh-CN/messages.md) · [Home](../../README.en.md) · [Inspect existing records](records.md) · [Command guide](product.md) · [Full schema](../message-v1.schema.json)

**One ticket was left. The system reserved two. How many payments went through? We don’t know.** The reservation counts tell us the system went over the limit. The payment records are missing. Reporting zero payments would change the facts.

People, agents and checkers can read the same message. Look at who reported what, which request it answers, what supports it and what’s missing. Switching the language of the explanation leaves the original words, numbers and results intact.

## Try one request and reply

Open the [check request](../../examples/messages/request.json) and the [checker’s reply](../../examples/messages/observation.json). This fictional example uses hashes of sample text for the program, contract and tools. It never contacts a ticket service.

| Field in the reply | What it tells you |
| --- | --- |
| `data.facts.tickets_available_before` and `tickets_reserved` | The system started with one ticket and reserved two. |
| `tickets_released` is `0` | The checker counted zero tickets released. |
| `within_capacity` is `false` and its `fact_validity` flag is `true` | Reservations exceeded capacity. The checker marked that observation as usable. |
| `payment_count` is `null` and its `fact_validity` flag is `false` | The count is unknown. The `missing` list identifies the payment records we need. |
| `execution_complete` is `false` | The check is incomplete. The reservation problem is still visible. |

After [installing Yanji](getting-started.md), run these commands from the repository. The first checks the request. The second checks the reply against that request.

```console
yanji message --input examples/messages/request.json --human --lang en
yanji message --input examples/messages/observation.json --parent examples/messages/request.json --human --lang en
```

**A successful check here means the format, digest and request link match.** It tells you nothing about who sent the message, whether the reservations actually happened or whether the program passed acceptance. This example has no supporting files.

To look up a field in an old receipt, use [`yanji records`](records.md). It creates a reading copy. Use `yanji-message/1` to exchange requests and replies directly. Existing files and interfaces can stay in place.

## Read the shared fields

Every message includes all the fields below. Keep fields whose value is `null`. Check unfamiliar versions and events before acting on them.

| Field | What to put there |
| --- | --- |
| `schema_version`, `kind`, `event`, `source` | Use `yanji-message/1`. The event table pairs each event with a category and a reporting role. Anyone can type a role into `source`. |
| `task_id`, `object_id`, `run_id` | The task, the subject and this run. Verification uses the contract ID for the subject and a separate attempt ID for each run. Proposals and individual exports have their own IDs. |
| `version`, `contract_sha256` | Hashes of the program version and contract. Check requests, observations, findings and verdicts require a version. Other events allow `version` to be `null`. Only reconciliation allows a `null` contract hash. |
| `recorded_at` | When someone recorded this message. Use UTC, e.g. `2026-12-12T08:00:01Z`. You can include one to six fractional digits and use `+00:00` in place of `Z`. `data.created_at` records when a check was requested. Neither time says when the checker observed the result. |
| `reply_to` | The original message’s `sha256` for replies. Use `null` otherwise. |
| `data` | The content for this event. Put domain fields where the event allows them, such as `facts` in a checker’s reply. Keep the top-level fields fixed. |
| `missing` | A list of distinct gaps. An empty list only means the sender named no gaps. |
| `evidence` | One relative `path` and file `sha256` per attachment. Use `[]` if there are none. |
| `sha256` | The digest of this message. Write every digest as 64 lowercase hexadecimal characters. |

## What each party reports

Keep separate records of what each party saw. If Yanji sent FAIL and the exporter received PASS, keep both.

| `event` | `kind` / `source` | What goes in `data` |
| --- | --- | --- |
| `draft` | `contract` / `author` | Original request `intent`, proposed `contract` and background `context`. |
| `confirmation` | `authorization` / `operator` | Answer a `draft` with `decision` set to `confirm_draft`. Resolve open questions and gaps in both messages first. Confirmation grants no permission to run or deliver. |
| `requirements` | `contract` / `host` | The full `contract` for this check. |
| `revision_authorization` | `authorization` / `operator` | Approval in `authorization`, with the proposal ID in `run_id`. Applying the change still requires signature and expiry checks. |
| `assignment` | `contract` / `host` | The `order` includes the task ID, contract and work instructions. |
| `agent_reply` | `claim` / `agent` | Answer an `assignment` with `action` set to `candidate` to request a check, `ask` with `questions`, or `blocked` with a `reason`. A candidate reply must list no gaps. An agent cannot grant itself a pass. |
| `check_request` | `action` / `host` | Which check to run (`check_id`), the tool digest (`tools_sha256`) and request time (`created_at`). A request alone cannot establish that a check ran. |
| `observation` | `observation` / `checker` | Reply to `check_request` with `check_id`, `facts`, `fact_validity`, `execution_complete` and paths in `raw_evidence`. |
| `findings` | `observation` / `host` | Also a reply to `check_request`. The host records its own `check_id` and `observation`. |
| `verdict` | `verdict` / `yanji` | Overall `verdict`, `execution_status` and individual `rule_results`. See the [four possible verdicts](reporting.md). |
| `received` | `observation` / `delivery` | The exporter’s record of `attempt_id`, `m_verdict`, `execution_status`, `delivery_eligible` and `reasons`. |
| `export` | `action` / `delivery` | `attempt_id`, `status`, whether the export happened (`published`), `destination` and `receipt_sha256`. Inspect the destination separately to see what’s there now. |
| `reconciliation` | `observation` / `reconciler` | The read-only comparison in `report`. It can neither approve nor block a delivery. People decide how to respond. |

The table describes what a message can express. The format itself doesn’t run commands or arrange for someone to confirm a draft.

## Connect an agent or checker

In the [external command settings](product.md), place `"protocol": "yanji-message/1"` alongside `argv` in the agent configuration or the checker’s `adapter` object. Tools that omit this setting keep their existing interface.

1. Read the message from standard input or `{request}`. Check the event, task and version. Agents get an `assignment`. Checkers get a `check_request`.
2. Write the full reply to `{response}`. Every fact needs a Boolean validity flag with the same name. If any flag is false or `missing` lists a gap, set `execution_complete` to `false`. Keep any failures you did observe. Checkers save files under `{output}`. Reserve `request.json`, `response.json` and `process/` for the command interface.
3. Match the reply against the request you kept. `reply_to` must match its digest. Compare the task, object, version, contract hash, run and any check ID. Separately check whether this request is still active and whether you’ve already handled the reply. An old pair can still match each other after the task moves on.

For agents using this format, check `response.message` in the `AGENT_RESPONSE` record. `request_sha256` and `response_sha256` identify the request and the validated reply. The latter stays `null` if no valid reply arrived.

Look in each attempt’s `messages/` folder for its requirements, check requests, findings and verdict. Each export has a separate `messages/` folder for the original verdict, the result the exporter received and the export record. If a record is missing, leave that question open.

After the [transfer demo](getting-started.md), send a reconciliation report to another program in the same format.

```console
yanji --store demo-run/host reconcile --task demo --delivery demo-run/delivery --message --lang en
```

To save a signed revision approval as a message, add `--message` to the `authorize-revision` command in the [command guide](product.md). `revise` still checks the signature and proposal.

## Compute the digest in your own program

The [JSON Schema](../message-v1.schema.json) describes the fields and types. Also verify the digest, match the original request and check the supporting files your task requires. The [reference code](../../src/yanji/exchange.py) includes `make`, `reply` and `validate`.

1. Read UTF-8 JSON. Reject duplicate keys, invalid characters and non-finite numbers. Remove only the outer `sha256`. Keep nested hashes, including those in `evidence`.
2. Sort every object’s keys by Unicode code point and keep array order. Use the Python encoding below without extra spaces, a newline or a byte order mark. Match number formatting and escape sequences when using another language. Use both sample files to compare your results.
3. Compute SHA-256 over those bytes. The function below takes a parsed message with duplicate keys already ruled out.

```python
import hashlib
import json

def message_digest(message):
    body = {key: value for key, value in message.items() if key != "sha256"}
    raw = json.dumps(body, ensure_ascii=False, allow_nan=False,
                     sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()
```

Resolve file paths relative to the agreed record directory. Separate parts with `/`. Avoid absolute paths, drive letters, backslashes, empty segments, `.`, `..` and repeated paths. If a checker supplies file digests, their paths must match `raw_evidence`. Even when `evidence` is empty, Yanji hashes the files listed in `raw_evidence` when running an external check. Hash the exact bytes of each original file. Reformatting can change its digest. Checking a message alone does not open attachments.

Keep the original messages and files, plus a trusted copy of the digests. Anyone who can overwrite both a file and its digest can recalculate the digest. Store independent copies outside the executing agent’s write access. [See what local checks can miss](records.md).
