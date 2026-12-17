# Adax heaters that follow the electricity price

A small Python script that makes Adax WiFi heaters follow the Swedish spot price. It runs for free on GitHub Actions every hour, with no Home Assistant, server or extra hardware.

From [@technestsetup](https://www.instagram.com/technestsetup).

## What it does

Every hour it fetches the spot prices for your area from [elprisetjustnu.se](https://www.elprisetjustnu.se) (today's, plus tomorrow's once they're out around 13:00), and then:

| Hour | What happens |
| --- | --- |
| The price is at least **50 öre** above the cheapest of the **next 8 hours** | Each room drops **2°** (never below its minimum, 17° by default). The heat is bought back once it's actually cheaper |
| One of the day's **4 cheapest** hours, with an hour at least **50 öre** dearer within the next 6 | Each room goes up **1°**, to store heat |
| Any other hour | The room stays at its normal temperature |

It works on top of your own heater schedule. The temperature the heater is set to, by you or by the schedule in the Adax app, is the baseline. If that changes, the script picks up the new value. A room that is already at or below its minimum (for example in vacation mode) is left alone.

If the day's prices barely differ (less than 30 öre between the cheapest and dearest hour), or the prices can't be fetched, nothing changes.

## Set it up (about 10 minutes)

1. **Get your own copy.** Click **Use this template → Create a new repository**. A private repository is fine.
2. **Make an Adax API credential.** In the Adax WiFi app go to **Account → Remote user client API → Add credential** and copy the password. Your **Account ID** is shown in the app too.
3. **Add them as GitHub secrets.** In your repository go to **Settings → Secrets and variables → Actions → New repository secret** and add:
   - `ADAX_CLIENT_ID`: your Account ID
   - `ADAX_CLIENT_SECRET`: the credential password

   Never put these in a file.
4. **List your rooms.** Go to **Actions → Adax → Run workflow**, keep the mode `rooms`, and run it. The log lists your rooms with their names and temperatures.
5. **Add your rooms to `adax.json`**, using the exact names from the list. You can give a room its own minimum and maximum:

   ```json
   {
     "area": "SE3",
     "rooms": {
       "Living room": {},
       "Bedroom": { "min": 18 },
       "Office": { "min": 17, "max": 22 }
     },
     "setback": 2,
     "boost": 1,
     "cheap_hours": 4,
     "min_spread_ore": 30,
     "min_gain_ore": 50,
     "lookahead_hours": 8,
     "min_temp": 17
   }
   ```

   Set `area` to your price area: `SE1`, `SE2`, `SE3` or `SE4`.
6. **Do a dry run first.** Run the workflow with the mode `run --dry`. The log shows what it would change without changing anything.
7. **Go live.** The workflow has a built-in hourly schedule, but GitHub often delays scheduled runs by hours or skips them. For reliable timing, trigger it from [cron-job.org](https://cron-job.org) (free) every hour:
   - Make a fine-grained GitHub token with access to **only this repository** and **Actions: Read and write**.
   - On cron-job.org, create a job running every hour (time zone Europe/Stockholm) that sends a `POST` to `https://api.github.com/repos/YOUR-NAME/YOUR-REPO/actions/workflows/adax.yml/dispatches`, with the body `{"ref":"main","inputs":{"mode":"run"}}` and these headers: `Accept: application/vnd.github+json`, `Authorization: Bearer YOUR-TOKEN`, `X-GitHub-Api-Version: 2022-11-28`, `Content-Type: application/json`.
   - A test run should answer **204**, and a new run shows up under **Actions**.

## Settings in `adax.json`

| Key | Default | Meaning |
| --- | --- | --- |
| `area` | `SE3` | Swedish price area |
| `setback` | `2` | Degrees down in the setback hours |
| `boost` | `1` | Degrees up in the cheap hours |
| `cheap_hours` | `4` | How many of the cheapest hours count as cheap |
| `min_spread_ore` | `30` | Do nothing on days when prices differ by less than this |
| `min_gain_ore` | `50` | How much dearer an hour must be than the cheapest coming hour before the heat is lowered (and how much dearer the coming hours must be before it's raised). Prices climb and fall gradually and reheating draws a lot of power at once, so a small gap saves nothing. `100` = 1 kr |
| `lookahead_hours` | `8` | How many coming hours to compare with |
| `min_temp` | `17` | Never set a room lower than this; a room's own `min` overrides it |

## Good to know

- **It costs nothing.** GitHub Actions is free for public repositories, and a private one stays far below the free monthly minutes: each run takes a few seconds.
- **GitHub pauses scheduled workflows** in a public repository after 60 days without any commits. If that happens, open **Actions** and enable it again, or keep your copy private.
- **GitHub's own schedule is unreliable.** Runs can be hours late or skipped, which is why step 7 uses cron-job.org. Keep the built-in schedule as a backup: a second run in the same hour changes nothing.
- **Adax can be slow to report a change.** The script always undoes its own change when the setback ends, even if Adax still shows the old target.
- The prices are averaged per hour from the quarter-hour prices.

## Disclaimer

This is a hobby project, not made by or affiliated with Adax. Use it at your own risk and keep an eye on your rooms for the first days.

## License

MIT
