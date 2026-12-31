# SUBANIMATIONS — Roblox Studio plugin

`SubAnimations.rbxmx` is a real plugin model file. It opens a dock widget inside
Studio that talks to your SUBANIMATIONS server.

## Install

1. Start the server: `python run.py` (from the project root).
2. Download `SubAnimations.rbxmx` from the website (`Install free`) or copy it
   from this folder.
3. In Roblox Studio: **Plugins → Plugins Folder**, then copy the file in and
   restart Studio. Or right-click the file and choose **Save to Roblox**.
4. Open **Game Settings → Security** and turn on **Allow HTTP Requests**.
5. Open **Plugins → SUBANIMATIONS**.

## Link your account

1. On the website, open **Account → Studio plugin → Create link code**.
2. In the plugin, paste the six-character code and press **Link**.

The plugin stores a token with `plugin:SetSetting`, so you only link once. Press
**Unlink** on the website to revoke it.

## What it does

- Write a story from one line, or paste your own script.
- Cycle through the real neural voices.
- Film it and watch the real render progress.
- Open the finished 1080 × 1920 MP4, or copy the six-character code.

## Rebuilding

Edit `source.lua`, then run:

```
python plugin/build.py
```

That regenerates `SubAnimations.rbxmx`.
