# Home Assistant Nextcloud Talk client

Send and receive notifications to/from Nextcloud Talk conversations.

Version 2.0.0 requires **Home Assistant 2026.12.1 or newer**.

## Installing

Clone the repository into `./custom_components/` of your Home Assistant config directory
(the integration folder must be `custom_components/ha_nextcloud_talk_client`), then restart
Home Assistant.

## Configuration

The integration is configured from the UI only (no YAML).

1. Settings → Devices & Services → Add Integration → **Nextcloud Talk client**.
2. Enter the Nextcloud URL, username and password (or application password).
3. Open **Configure** to set the conversations to listen to and the poll interval.

The `notify: - platform: nextcloudtalk` block from `configuration.yaml` must be removed.

## Sending messages

```yaml
action: notify.send_message
target:
  entity_id: notify.nextcloud_talk_client
data:
  message: "Temp is {{ states('sensor.atc_temperature_2bab3b') }} °C"
```

`target` accepts a conversation name, a Nextcloud user id (a 1:1 conversation is
created automatically) or a conversation token. Conversations are resolved on
demand, so they do not have to be listed in the integration options.

With attachments and multiple conversations:

```yaml
action: ha_nextcloud_talk_client.send_message
data:
  target:
    - user1
    - room2
  message: snapshot23
  data:
    "snapshot23_{{ context.id }}.jpg": /config/www/tmp/snapshot23.jpg
```

## Receiving messages

Incoming messages fire the `nctalk_command` event with `message`, `sender`,
`sender_name` and `room` fields:

```yaml
alias: Nextcloud Talk command
trigger:
  - platform: event
    event_type: nctalk_command
condition:
  - condition: template
    value_template: "{{ trigger.event.data.message | upper == 'DOIT' }}"
action:
  - action: notify.send_message
    target:
      entity_id: notify.nextcloud_talk_client
    data:
      message: "do {{ trigger.event.data.message }} for {{ trigger.event.data.sender }}"
```
