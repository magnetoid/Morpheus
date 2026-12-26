---
summary: Gives staff their roles, shows what each role can do, and controls whether those limits are enforced yet.
---

## What it's for
This defines who can do what in the dashboard. Six ready-made roles cover common jobs — admin, marketing manager, inventory manager, support agent, analyst and content editor — each with its own set of permissions, and you can write roles of your own.

## Set it up
Give each staff member a role in [](page:roles). Then decide how strictly roles are enforced with [the enforcement setting](field:rbac.enforcement_mode): "Log only" (the default) blocks nothing and notes what would have been blocked; "Enforce" refuses anyone without the right role; "Off" skips the check. While roles are enforced, the menu, the search and the home page show each person what their role opens. As the owner you always pass, so you cannot lock yourself out.

## Common tasks
- Give someone a role, or take one away, in [](page:roles). With several channels, a role can apply to one of them.
- Write a role of your own with "New role" there: name it and tick what it may do. Being allowed to change something always includes seeing it.
- Before you switch to "Enforce", read "Who would lose what" on the same page: it lists what each person did in the last seven days that their role does not allow.

## Good to know
Only the owner, or someone with the Admin role on every channel, can give roles or change how they are enforced, whatever the setting says. Nobody can give a role that can do more than they can. Built-in roles cannot be changed or deleted, and neither can a role someone still holds be deleted. Switching to "Enforce" is refused while a staff member has no role, unless you tick that you accept it. Every change is in [the audit log](page:observability/audit). Linda can tell you which roles exist, but she cannot give one or change the enforcement setting.
