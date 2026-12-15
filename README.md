# Curator for Home Assistant

Curator turns your interests into current, AI-curated feeds. Each feed is one
sensor whose attributes hold a structured list of verified stories with
display-ready images, for Home Assistant dashboards, templates, automations
and third-party dashboards such as Dashable.

Everything is configured in the UI. No YAML, scripts or add-ons.

## How it works

1. An AI with live web search finds candidate stories for a feed.
2. Curator fetches every article itself and rejects anything it cannot verify:
   invented or dead links, homepages, off-topic pages, stories outside the
   time window, excluded sources and duplicates.
3. The article's own image is downloaded, validated, re-encoded and served
   from Home Assistant. If there is none, bundled category artwork is used.
4. The result is published to the feed sensor. If a refresh fails, the last
   good result stays in place and is marked stale.

## Your AI, your keys

Curator ships with no keys. You connect your own AI in Home Assistant, and you
can add several connections and choose one per feed.

| Connection | Where the key lives | Verification |
|---|---|---|
| Existing Home Assistant AI agent | In that agent's own integration; Curator never reads it | Article retrieval |
| Gemini API key | Home Assistant config-entry storage, masked and redacted from diagnostics | Article retrieval plus Google Search citations |

For the agent option, use a dedicated conversation agent with web search
enabled and Assist/device control turned off. Curator refuses agents that can
control your home.

AI usage may be billed by your provider. Each refresh is one AI request, and
each connection has a daily request limit. That limit is not a spending cap.

## Install

1. HACS → Integrations → menu → Custom repositories → add
   `https://github.com/robot-one-software/ha-curator` as an Integration.
2. Install **Curator** and restart Home Assistant.
3. Settings → Devices & services → Add integration → **Curator**.
4. Connect an AI, then use **Add feed** on the Curator page.

## Feeds

Each feed has a name, an AI connection, interests, region and language,
categories, preferred and excluded sources, a time horizon, a story limit
(1–20), a refresh interval, optional active hours and an image mode. Editing
or pausing a feed keeps its entity and cached data.

Curator asks the AI for a few more stories than the limit and trims after
verification, so a rejected link does not shorten the feed. **Thorough
discovery** goes further: one AI request per category (up to four), merged
and de-duplicated. Use it when an AI agent keeps returning only a handful of
stories; each request counts against the connection's daily limit.

Active hours are inclusive and run on the hour in Home Assistant's time zone:
08:00–20:00 hourly is 13 refreshes a day.

## Sensor

`sensor.curator_<feed name>` — state is the number of stories.

| Attribute | Meaning |
|---|---|
| `stories` | Ordered list of story objects |
| `headlines` | Headline strings in the same order |
| `status` | `ok`, `partial`, `refreshing`, `stale`, `error`, `paused` or `not_ready` |
| `last_updated`, `last_attempt`, `next_update` | ISO 8601 timestamps |
| `stale`, `last_error` | Set when the latest refresh failed |
| `story_count`, `image_count`, `article_image_count` | Counts |
| `discovered_count`, `rejected_count` | What the AI returned and what was dropped |
| `feed_name`, `feed_id`, `ai_connection`, `schema_version`, `batch_id` | Identity |

Story fields: `id`, `headline`, `summary`, `source`, `url`, `published`,
`importance` (1–10), `category`, `breaking`, `verification`, `image_url`,
`image_fallback_url`, `image_alt`, `image_credit`, `image_type` (`article`,
`representative` or `none`), `image_search_query`, `image_local`,
`image_local_path`, `image_original_url`, `image_original_credit`,
`image_original_type`, `image_source_url`, `image_license`, and the
`image_fallback_*` provenance fields. Unknown values are `null`.

`stories` and `headlines` are excluded from Recorder history.

Template example:

```jinja
{{ state_attr('sensor.curator_ai_news', 'stories') | map(attribute='headline') | list }}
```

In Dashable, point a collection widget at the sensor's `stories` attribute and
map `headline`, `summary`, `source`, `published`, `category`, `image_url`,
`image_fallback_url` and `url`.

Each feed also has a **Refresh** button, and the `curator.refresh` action
refreshes selected feeds or all enabled feeds.

## Images and privacy

Images are stored in `<config>/www/curator` and served at `/local/curator/…`.
Files under `/local` can be read by anyone who has the URL, so only images are
stored there. Choose **No images** if you do not want that. Category artwork is
labelled `representative` and is never presented as a photo of the event.

Image links use your external or Nabu Casa URL when available, otherwise the
internal URL; you can override the base URL in the integration options.

Only the feed settings you enter are sent to the AI. Entity states, your
address and other Home Assistant data are never sent.

## Development

```sh
pip install -r requirements_test.txt
pytest -q
python scripts/gen_assets.py   # regenerate category artwork
```
