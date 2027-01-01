---
summary: Controls for Janus, the engine behind Linda: her model, limits, standing instructions and what she has learned.
---

## What it's for
This page controls Janus, the engine Linda runs on: whether she answers at all, which AI model she uses, how many steps and how long she may take on one message, any standing instructions she should always follow, and whether she keeps notes and skills between conversations.

## Set it up
Switch Linda on, and decide where her model comes from: the store's own AI provider, set in Settings → AI, or a provider and model you pin here just for her, with its own key. Add standing instructions if you want her to always answer a certain way.

## Common tasks
- Turn Linda on or off for everyone in [](page:engine).
- Pin a specific provider and model for Linda, instead of the store's default.
- Add standing instructions Linda should always follow.
- Set how many tool steps and how many seconds she gets for one message.
- Choose whether Linda looks up the store tool she needs (the default, far fewer tokens) or gets every store tool with each step.
- Decide who answers when a provider fails: every other one with a key (the default), or only the ones you tick, in order.
- Choose how she writes, when a long chat is summarised or starts afresh (with a recap, to cost less), and how much room her notes have.
- Run the connection test to confirm Linda can reach her model.
- Delete a note, a skill, or all of Linda's lessons you don't want her using any more.
- See which Janus build runs, whether it passes its checks, and whether GitHub has a newer one.

## Good to know
Your own reply in the chat is the only thing that approves a change. Her model, provider, key and standing instructions are yours alone: Linda can't change them, even when asked. She has no shell, file or code access and cannot open web pages; she can only search the web, while that is switched on. When a provider's key is refused, its account has no credit or it is down, the next one answers the same message, the chat says which, and you get a notification. She works on one message per chat at a time. If you close the page, she still finishes; her answer waits in the chat, and with "Email me Linda's answer" on it is also emailed to you.
