# Adax heaters that follow the electricity price

A small Python script that makes Adax WiFi heaters follow the Swedish spot price. It runs for free on GitHub Actions every hour, with no Home Assistant, server or extra hardware.

From [@technestsetup](https://www.instagram.com/technestsetup).

## What it does

Every hour it fetches today's spot price for your area from [elprisetjustnu.se](https://www.elprisetjustnu.se), and then:

| Hour | What happens |
| --- | --- |
| One of the **6 most expensive** hours of the day | Each room drops **2°** (never below its minimum, 17° by default) |
| One of the **4 cheapest** hours | Each room goes up **1°**, to store heat |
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
     "expensive_hours": 6,
     "cheap_hours": 4,
     "min_spread_ore": 30,
     "min_temp": 17
   }
   ```

   Set `area` to your price area: `SE1`, `SE2`, `SE3` or `SE4`.
6. **Do a dry run first.** Run the workflow with the mode `run --dry`. The log shows what it would change without changing anything.
7. **Go live.** That's it: the workflow now runs at two minutes past every hour. You can also start it by hand with the mode `run`.

## Settings in `adax.json`

| Key | Default | Meaning |
| --- | --- | --- |
| `area` | `SE3` | Swedish price area |
| `setback` | `2` | Degrees down in the expensive hours |
| `boost` | `1` | Degrees up in the cheap hours |
| `expensive_hours` | `6` | How many of the day's priciest hours count as expensive |
| `cheap_hours` | `4` | How many of the cheapest hours count as cheap |
| `min_spread_ore` | `30` | Do nothing on days when prices differ by less than this |
| `min_temp` | `17` | Never set a room lower than this; a room's own `min` overrides it |

## Good to know

- **It costs nothing.** GitHub Actions is free for public repositories, and a private one stays far below the free monthly minutes: each run takes a few seconds.
- **GitHub pauses scheduled workflows** in a public repository after 60 days without any commits. If that happens, open **Actions** and enable it again, or keep your copy private.
- **GitHub's schedule isn't exact.** A run can start a few minutes late when GitHub is busy.
- The prices are averaged per hour from the quarter-hour prices.

## Disclaimer

This is a hobby project, not made by or affiliated with Adax. Use it at your own risk and keep an eye on your rooms for the first days.

## License

MIT
