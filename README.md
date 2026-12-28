# Custom Calendar for Home Assistant

[![hacs_badge](https://img.shields.io/badge/HACS-Custom-orange.svg)](https://github.com/hacs/integration)
![Validate with hassfest](https://github.com/murianwind/custom_calendar/workflows/Validate%20with%20hassfest/badge.svg)
![HACS Validation](https://github.com/murianwind/custom_calendar/workflows/Validate/badge.svg)
![Tests](https://github.com/murianwind/custom_calendar/workflows/Tests/badge.svg)

[한국어](https://github.com/murianwind/custom_calendar/blob/main/README.ko.md)

Custom Calendar creates a dedicated calendar entity that collects only the events you care about from your existing Home Assistant **calendars** and **to-do lists**. Pick one or more sources, enter a keyword (for example `Trip`, `Vacation` or a project name), and you get a single calendar with just the matching items. To-do items that have a due date are shown as calendar events too.

## ✨ Features

- **Keyword filtering**: keeps only events whose title contains your keyword (case-insensitive). Leave the keyword empty to include everything.
- **Multiple sources**: choose several calendars and/or to-do lists in one entry. They are searched with the same keyword and merged into one entity.
- **To-do list support**: to-do items with a due date appear as events. Completed items are marked with ✅. See [How items are collected](#-how-items-are-collected).
- **Custom entity ID**: the Unique ID you enter becomes the entity ID, for example `calendar.company_trip`.
- **Offset alerts**: add `!!60` to an event title and the `offset_reached` attribute turns `true` 60 minutes before the event starts.
- **Rich attributes**: `start_time`, `end_time`, `location`, `description` and more, ready for automations and dashboards.
- **Change settings any time**: use the **Configure** button to change sources, keyword, offset marker and look-ahead range. Entries created with a single calendar in older versions keep working unchanged, and you can add more sources to them here.
- **Refresh on demand**: call the `custom_calendar.refresh` service, and entities also refresh by themselves when a source comes back online.
- **Resilient to source failures**: if one source stops responding, the others keep working and the current event does not flicker. See [Reliability](#-reliability).
- **English and Korean UI**.

## 🚀 Installation

### Option 1: HACS (recommended)

1. Open **HACS > Integrations**, open the top-right menu and choose **Custom repositories**.
2. Enter `https://github.com/murianwind/custom_calendar` as the repository and select `Integration` as the category.
3. Find `Custom Calendar` in the list and install it.
4. **Restart** Home Assistant.

### Option 2: Manual

1. Download the `custom_components/custom_calendar` folder from this repository.
2. Copy it into the `custom_components` folder of your Home Assistant configuration directory.
3. **Restart** Home Assistant.

## ⚙️ Setup

1. Go to **Settings > Devices & services > Add integration**.
2. Search for `Custom Calendar` and select it.
3. Fill in the form:

| Field | Description |
| :--- | :--- |
| Source(s) | One or more calendars and/or to-do lists to read from. Another Custom Calendar can be a source, but a Custom Calendar cannot read from itself, directly or through another Custom Calendar. If an older entry was saved that way, that source is skipped and a warning is logged. Other events that came through that source are left out as well. |
| Name | Display name of the new calendar, for example `Business trips`. |
| Unique ID | Becomes the entity ID. `company_trip` creates `calendar.company_trip`. An ID that is already in use is rejected, including one that only differs in spelling and becomes the same entity ID (`Company Trip` when `company_trip` exists). |
| Search keyword | Only items whose title contains it are shown. Empty means all items (clearing it in **Configure** also returns to all items). The same keyword is applied to every selected source. |
| Offset marker | The symbol used for offset alerts. Default: `!!`. It cannot be empty or only spaces. |
| Look-ahead range | How many days ahead to look for the current or next event. Default 30, maximum 365. |

To change an existing entry later, open the integration and press **Configure**. Sources, keyword, offset marker and look-ahead range can be edited there. Name and Unique ID cannot be changed after creation.

## 🔎 How items are collected

**Calendar sources**: events that overlap the period and whose title contains the keyword are used, whether they are all-day or timed.

**To-do list sources**: only items that have a due date are used. The keyword is matched against the item title.

| To-do item | Shown as |
| :--- | :--- |
| Due date only | An all-day event |
| Due date and time | A 30-minute event that starts at the due time |
| No due date | Not shown (items are judged one by one, so a list can mix both kinds) |
| Completed | Title starts with ✅ |

The item description is used as the event description. To-do items have no location.

**Where the results appear**

- **Entity state and attributes**: the event that starts earliest within the look-ahead range, meaning the one in progress or the next one. Completed to-do items and items that are already past are left out.
- **Calendar view**: shows everything in the period you are looking at, including completed to-do items with ✅.

## 📊 Entity attributes

| Attribute | Description | Example |
| :--- | :--- | :--- |
| `message` | Event title | `Tokyo trip !!60` |
| `all_day` | Whether it is an all-day event | `true` / `false` |
| `start_time` | Event start | `2026-05-04 09:00:00` |
| `end_time` | Event end | `2026-05-05 18:00:00` |
| `location` | Location | `Tokyo office` |
| `description` | Event description | `Project meeting` |
| `offset_reached` | Whether the offset time has been reached | `true` / `false` |
| `friendly_name` | Title of the current or next event | `Tokyo trip !!60` |

When there is no matching event, only `offset_reached` (`false`) and `friendly_name` (the entity name) are provided.

## ⏰ Offset alerts

Write the offset marker followed by the number of minutes in the event title, for example `Tokyo trip !!60`. From 60 minutes before the start, `offset_reached` is `true`. It stays `true` while that event is the current one.

- Every digit after the last marker is read together as the minutes, so put the marker and number at the very end of the title (`Tokyo trip !!60 room 5` would be read as 605 minutes).
- Titles without the marker, or without digits after it, never trigger the alert.
- It works the same way for to-do item titles.

## 🔧 Services

| Service | Description |
| :--- | :--- |
| `custom_calendar.refresh` | Immediately re-reads every source and updates all Custom Calendar entities. It takes no parameters. |

Entities also refresh automatically when a source calendar or to-do list changes from unavailable back to normal, so you do not have to wait for the next scheduled update.

```yaml
action: custom_calendar.refresh
```

## 🛠 Automation example

Get a notification one hour before an event starts (the event title contains `!!60`):

```yaml
alias: "Notify one hour before the trip"
trigger:
  - platform: state
    entity_id: calendar.company_trip
    attribute: offset_reached
    from: false
    to: true
action:
  - service: notify.mobile_app_my_phone
    data:
      title: "Event reminder"
      message: "{{ state_attr('calendar.company_trip', 'message') }} starts soon!"
```

## 🛡 Reliability

- If one source fails or is temporarily unavailable, the other sources keep working.
- For a failed source, the upcoming events received last time are used, so the current event does not flicker. These are kept in memory only, so after a restart they exist again only after the source has answered once.
- If every source fails, the previous event is kept.
- A source that is still syncing with its server is skipped quietly. Other failures are written to the log as a warning once, until the source recovers.
- The entity becomes unavailable only when none of the selected sources exist in Home Assistant any more.

## ❓ Troubleshooting

- **Nothing is shown**: check the keyword, make sure to-do items have a due date, and make sure the look-ahead range is long enough.
- **A completed to-do item is missing from the entity**: this is intended. Completed items only appear in the calendar view, with ✅.
- **Need more details**: add the following to `configuration.yaml`, restart, and check the log.

```yaml
logger:
  logs:
    custom_components.custom_calendar: debug
```

## 📄 License

This project is licensed under the [MIT License](https://github.com/murianwind/custom_calendar/blob/main/LICENSE).

## 💬 Feedback

Found a problem or have an idea? Please open an [issue](https://github.com/murianwind/custom_calendar/issues).
