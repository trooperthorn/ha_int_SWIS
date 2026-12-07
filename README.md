# SolarWinds Observability (SWIS) for Home Assistant

A Home Assistant custom integration for **SolarWinds Observability Self-Hosted**
(the Orion Platform). It connects to the SolarWinds Information Service (SWIS)
REST API and exposes each monitored **Node** as a Home Assistant device, with
sensors for CPU load, memory usage, and per-volume ("drive") disk usage.

Each device links back to the node's page in the SolarWinds Web Console.

See [docs/README.md](docs/README.md) for design notes.

## Features

- **Devices**: one Home Assistant device per SolarWinds node (`Orion.Nodes`).
- **Sensors** per node:
  - **State**: Up / Down / Warning / etc. (from `Orion.Nodes.Status`), with
    IP address, vendor, machine type, location and other details as attributes.
  - **CPU utilization** (%)
  - **Memory utilization** (%), with total memory (GB) as an attribute
  - **Uptime**: how long the node has been up, e.g. `2 Days`, from
    `Orion.Nodes.SystemUpTime`, with the last boot time as an attribute
  - **Response time** (ms): disabled by default, diagnostic entity
  - **`<Volume> used`** (%): one sensor per fixed disk/volume on the node,
    with size/used/free (GB) as attributes
- **Unavailable metrics stay unavailable**: SolarWinds reports `-2` on a
  gauge metric (CPU, memory, response time, volume percent used) when it
  could not collect a value. Rather than show `-2` as a reading, the
  affected sensor goes unavailable until SolarWinds reports a real value.
- **Cross-integration device matching**: when SolarWinds can determine a
  node's MAC address (via the NPM module's interface data, if licensed),
  it's attached to the device as a network connection. Other integrations
  that identify the same physical device by MAC, e.g. **UniFi Network**,
  will merge into the same Home Assistant device instead of creating a
  second one.
- **Web Console link**: each device's "Visit device" link opens that exact
  node in the SolarWinds Web Console
  (`.../Orion/NetPerfMon/NodeDetails.aspx?NetObject=N:<NodeID>`). The
  console's own address is auto-detected from `Orion.Websites` (the primary
  web server, or `ExternalUrl` if your deployment sets one), so it doesn't
  need to be typed in; see [Configuration](#configuration) to override it.
- New nodes and volumes discovered by SolarWinds are automatically added as
  entities on the next poll, with no reconfiguration needed.

## Requirements

- SolarWinds Observability Self-Hosted (Orion Platform), release 2023.1 or
  later, with the SWIS REST API reachable on port **17774**.
- An Orion account (local or Active Directory) with permission to read
  `Orion.Nodes` and `Orion.Volumes`. A dedicated, least-privilege, read-only
  account is recommended; see
  [accounts-and-permissions](https://github.com/trooperthorn/SolarWinds_OrionGuides/blob/main/docs/automation/accounts-and-permissions.md).

## Installation

Requires Home Assistant 2026.12.0 or later.

<!-- ha-marketplace:exclude-start -->
### Marketplace

[![Open your Home Assistant instance and open a repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=trooperthorn&repository=ha_int_SWIS&category=integration)

1. Open the link above. The Marketplace (**Settings → Marketplace**) offers to
   add this repository as a custom repository, which needs a GitHub
   connection.
2. Install **SolarWinds Observability (SWIS)**. A first install loads without
   a restart; an update asks for one.

### Manual

1. Copy `custom_components/swis` into your Home Assistant `config/custom_components/`
   directory.
2. Restart Home Assistant.
<!-- ha-marketplace:exclude-end -->

## Configuration

Configuration is done entirely through the UI:

1. Go to **Settings → Devices & Services → Add Integration**, and search for
   **SolarWinds Observability (SWIS)**.
2. Enter:
   - **Host or IP address** of the SolarWinds server
   - **SWIS REST port** (default `17774`)
   - **Username** / **Password**: an Orion local or AD account
   - **Verify SSL certificate**: SWIS presents a self-signed certificate by
     default; see the note below
   - **Web Console URL override** (optional): normally left blank; the
     console's base URL is auto-detected from `Orion.Websites` each poll.
     Set this only if that address isn't reachable by the browser using the
     integration (e.g. an internal FQDN behind a reverse proxy), e.g.
     `https://orion.example.com`.

After setup, use the integration's **Configure** option to set the polling
interval and which volume types (e.g. `Fixed Disk`) are exposed as sensors.

### About TLS

By default SWIS presents a self-signed certificate. If your server uses one
and you don't want to disable verification, issue it a certificate from your
internal CA (or your public CA) and Home Assistant's normal certificate trust
will apply. Turning off "Verify SSL certificate" is supported for lab/test
setups, but the connection carries your SolarWinds credentials, so prefer a
trusted certificate in production.

## How it works

The integration polls the SWIS REST `/Query` endpoint (`POST .../Json/Query`)
with parameterized SWQL, authenticating over HTTP Basic Auth as documented in
the [SWIS REST API guide](https://github.com/trooperthorn/SolarWinds_OrionGuides/blob/main/docs/swis/rest-api.md).
It is entirely read-only: no writes are made to your SolarWinds server.

Each poll runs:

- `SELECT ... FROM Orion.Nodes` for node inventory, status and performance
- `SELECT ... FROM Orion.Volumes WHERE VolumeType IN @volumeTypes` for disk
  capacity, joined to nodes by `NodeID`
- `SELECT ... FROM Orion.NPM.Interfaces WHERE PhysicalAddress IS NOT NULL` for
  MAC addresses (best-effort; requires the NPM module)
- `SELECT ... FROM Orion.Websites` for the web console's own address, unless
  a manual override is configured

## Brand assets

The integration ships its icon and logo in `custom_components/swis/brand/`.
Since Home Assistant 2026.3, a custom integration's own `brand/` folder
supplies the images Home Assistant shows for it, so they do not have to be
submitted to [home-assistant/brands](https://github.com/home-assistant/brands).

## Credits

Built against the API reference in
[trooperthorn/SolarWinds_OrionGuides](https://github.com/trooperthorn/SolarWinds_OrionGuides).

## License

MIT
