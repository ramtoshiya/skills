Lens: Modern Web Guidance. It holds current web platform practice for the patterns this change builds, such as native dialogs and popovers instead of hand-made overlays, tooltips that touch and keyboard users can reach instead of information only in a `title` attribute, scroll affordances, accessible forms and tables, and contrast.

1. Retrieve the guides named above. For each other UI pattern the change builds, search once and retrieve the guide that matches.
2. Compare the changed code with each guide. A finding is a place where the change does what a guide says not to do, or builds by hand what the guide's platform feature already provides. Name the guide id as `rule`.
3. Check whether the repository already has a helper, component, or utility that does what the guide asks, such as an existing popover component or a scroll-hint utility, and say so in `fix` when the change does not use it.
4. Skip guidance that the change does not touch. A guide's fallback advice applies only to features that are not Baseline widely available.
