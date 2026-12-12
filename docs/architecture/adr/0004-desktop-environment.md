# ADR-0004: Desktop environment on TRINETRA OS

- **Status:** Accepted (evidence pending). Accepted by the product owner on 2026-12-12 under [ADR-0011](0011-product-owner-acceptance.md);
  the decision criteria below are now mandatory verification gates.
- **Proposed default:** stock **GNOME on Wayland**, with a dedicated **TRINETRA session** that launches the app full-screen.
  An optional locked-down **kiosk** session is available for single-purpose stations.
- **Decided by:** the #35 prototype image, followed by #38
- **Date:** 2026-12-12
- **Issue:** #26 (epic #9). Related: #10, #12, #35, #38, #73.

## Context

- Epic #12 says TRINETRA OS boots into the TRINETRA desktop as the primary session.
- The epic also says: "Do not fork large upstream desktop components without a compelling reason."
- Analysts still need system functions that a desktop environment already provides: network, displays, accessibility,
  input methods, power, printing and multi-monitor support.
- Epic #10 builds the analyst shell *inside* the app (launcher, workspaces, command palette), not as the OS shell.

## Options

| Option | Strengths | Weaknesses |
|---|---|---|
| **A. GNOME (Wayland) + TRINETRA session** | Mature accessibility (Orca, high contrast, scaling), strong HiDPI and multi-monitor support, and system settings for free. GNOME Kiosk is available for a locked-down variant. Available on both shortlisted bases: Fedora Atomic desktop images (Silverblue) and Debian. The bootc *base* image has no desktop, so it is added in the image build (ADR-0003). | Heavier than a minimal compositor. GNOME's UX has to be constrained through policy (dconf locks) rather than code. |
| B. KDE Plasma + TRINETRA session | Highly configurable, and kiosk/lockdown is built in. | Would need a Fedora KDE (Kinoite) base instead of the GNOME-based Silverblue image. More configuration surface to secure and test. |
| C. Minimal kiosk compositor (cage, sway) | Tiny attack surface; the app is the only thing on screen. | We would rebuild settings, accessibility, displays and Wi-Fi UI ourselves. Too much for a workstation. |
| D. Custom compositor / shell | Full control. | A large fork-or-build effort, which the epic explicitly discourages. |

## Proposed default: A

Product-owner input (2026-12-12): the **normal analyst session is locked down**.

The TRINETRA session is a session file plus a dconf profile and polkit rules. It:

- autostarts the app full-screen;
- provides **no terminal and no software installation** for analyst accounts; installing software or opening a shell
  needs an admin account;
- locks extensions, unmanaged autostart and other settings an analyst shouldn't change;
- leaves accessibility, display, network and input settings available.

An optional **kiosk** session uses GNOME Kiosk with the app as its only client, for single-purpose stations.

## Decision criteria (#35, #38)

- First boot reaches the TRINETRA session with no manual steps.
- Orca, keyboard-only navigation, 200% scaling and two external monitors work in the session.
- The lockdown policy is enforced and documented. In the **normal analyst session**, an analyst account cannot open a
  terminal, install software or start arbitrary programs without admin credentials. In **kiosk mode**, the TRINETRA app
  is the only thing that runs.

## Consequences

- No forks: everything is upstream GNOME plus configuration.
- The in-app shell (#29) must not duplicate OS functions such as Wi-Fi or display settings. It deep-links to GNOME
  Settings instead, or #73 wraps them.

## Rejected alternatives

- **C:** it moves too much system UI into TRINETRA scope.
- **D:** contradicts the epic's no-fork guidance.
- B remains a fallback if GNOME lockdown proves insufficient in #38.

## Open questions

- Is a kiosk session needed in the first release? This depends on the #27 personas.
- Should the lockdown policy (dconf, polkit, app allowlist) be owned by #38 or by #59 (OS hardening)?
- How do admins and support staff get a shell? Draft: a separate admin account, with sessions audited (#60).
