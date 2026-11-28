# DC Sports feed for DAKboard

This combines several sports feeds into one feed for a DAKboard RSS block:

- newest stories first
- only stories from the last 41 hours
- each story keeps its headline, its short summary (up to 400 characters), its source and the time it was posted
- no pictures
- at most 15 stories from each feed, so one outlet can't crowd out the others

GitHub runs `merge_feeds.py` every 30 minutes and saves the result as `docs/feed.xml`. GitHub Pages then makes that file available at a web address you give DAKboard. Everything here is free.

## Setup (about 15 minutes, all on github.com)

1. **Make an account.** Sign up at https://github.com if you don't have one. Note your username.

2. **Make a repository.** Click **+** (top right) → **New repository**.
   - Name: `dc-sports-feed`
   - Choose **Public**
   - Tick **Add a README file**
   - Click **Create repository**

3. **Upload the script.** In the new repository, click **Add file** → **Upload files**. Drag in `merge_feeds.py` and this `README.md`, then click **Commit changes**.

4. **Add the schedule.** Click **Add file** → **Create new file**.
   - In the name box, type exactly `.github/workflows/update-feed.yml`. GitHub turns each `/` into a folder as you type.
   - Paste the whole contents of `update-feed.yml` into the big box. The same text is also at the end of this file.
   - Click **Commit changes**, then **Commit changes** again.

5. **Run it once.** Open the **Actions** tab. If GitHub asks, click the button to enable workflows. Click **Update DC sports feed** on the left, then **Run workflow** → **Run workflow**. After about a minute you should see a green check mark, and a `docs` folder will appear in the repository.
   - If the run fails at the "Save the feed" step, go to **Settings** → **Actions** → **General**. Under **Workflow permissions**, choose **Read and write permissions** and click **Save**. Then run the workflow again.

6. **Publish it.** Go to **Settings** → **Pages**. Under **Build and deployment**, set **Source** to **Deploy from a branch**, set the branch to **main**, and set the folder to **/docs**. Click **Save**. Wait two or three minutes.

7. **Check the address.** Open this in your browser, putting your username in lower case:
   `https://YOUR-USERNAME.github.io/dc-sports-feed/feed.xml`
   You should see the stories as XML.

8. **Use it in DAKboard.** In the RSS block, remove the old feeds and add just that address.
   - Turn **Show Descriptions** on and **Show Images** off.
   - Each summary already starts with the source and posting time, for example: *Washington Sun · Sat 8:23 AM — …* (times are Eastern). If you also turn on DAKboard's **Show Source & Timestamp**, the time will appear twice, and DAKboard may label every story "DC Sports". You can turn that setting off, or turn off the built-in label in the script (see below).

## Changing settings later

Open `merge_feeds.py` on GitHub, click the pencil icon, edit the **SETTINGS** section near the top, and click **Commit changes**. The next run uses the new settings. You can also start a run right away from the Actions tab.

- **Add or remove a feed:** edit the `FEEDS` list. Each line needs a `name` and a `url`.
- **Show only stories that mention certain words:** add `"keywords"` to a feed's line. This is useful because The Athletic's team feeds also carry league-wide stories. For example:
  `{"name": "The Athletic", "url": "https://www.nytimes.com/athletic/rss/football/dcunited/", "keywords": ["D.C. United", "DC United"]},`
- **Change the time window:** `MAX_AGE_HOURS = 41`
- **Change how many stories each feed can contribute:** `MAX_PER_FEED = 15`. If you raise it, raise `MAX_TOTAL = 90` too, so the combined feed has room. A good value is the number of feeds times `MAX_PER_FEED`.
- **Change the summary length:** `SUMMARY_MAX_CHARS = 400`
- **Remove the "Source · time —" label from summaries:** `ADD_SOURCE_AND_TIME_TO_SUMMARY = False`

## Good to know

- **Timing.** GitHub sometimes starts scheduled runs late when it's busy, and DAKboard checks feeds hourly. A new story can take an hour or more to appear on the screen.
- **Failures.** If one source can't be reached, that run skips it and lists a warning in the Actions log. If none can be reached, the previous feed stays in place and GitHub emails you that the run failed.
- **Short feed.** Stories with no posting date are left out, because their age can't be checked. In quiet stretches, like holidays and off-seasons, the 41-hour window may leave only a few stories.
- **It stays on.** GitHub turns off schedules in repositories with no activity for 60 days. Each run saves the updated feed, which counts as activity.
- **It's public.** The feed contains only public headlines and short summaries.

## update-feed.yml

```yaml
name: Update DC sports feed

on:
  schedule:
    - cron: "7,37 * * * *"   # every 30 minutes
  workflow_dispatch:          # adds a "Run workflow" button for manual runs

permissions:
  contents: write             # lets the job save docs/feed.xml back to the repository

concurrency:
  group: update-feed
  cancel-in-progress: false

jobs:
  update:
    runs-on: ubuntu-latest
    timeout-minutes: 10
    steps:
      - name: Get the files
        uses: actions/checkout@v6

      - name: Build the combined feed
        run: python3 merge_feeds.py

      - name: Save the feed
        run: |
          git config user.name "github-actions[bot]"
          git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
          git add docs
          if git diff --cached --quiet; then
            echo "Feed unchanged."
          else
            git commit -m "Update feed"
            git push
          fi
```
