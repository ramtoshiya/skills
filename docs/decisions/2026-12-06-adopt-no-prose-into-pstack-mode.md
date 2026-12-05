# pstack-mode adopts upstream's no-prose skill with an adapting patch

## Owner's words

"Lets adopt no-prose with proper patch just like other patched skills." (2026-12-06 05:25 +09:00, bb thread thr_me6nhzaesz message 324)

## Situation

An upstream update of `pstack-mode` brought a new `/no-prose` skill into the fork's mirror. The update left it out of the package, and its report said that the skill's ablation step follows the `poteto-mode` eval playbook, which the package does not ship. Other selected skills that point at unshipped parts of pstack are rewritten by the fork's generator.

## Scope

The `/no-prose` skill in `pstack-mode`.
