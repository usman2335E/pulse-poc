# PRD: Project Falcon (Smart Routing)

Status: Approved | Owner: Product, Routing team | Last updated: {v49_date}

## Summary

Project Falcon is the internal code name for **Smart Routing**. In code and in usage data it is the feature flag **auto_assign_v2**. It replaces Round-Robin Assignment (flag auto_assign_v1) with routing that picks the best available agent using skills, current workload and past conversations.

## Names

| Context | Name |
|---|---|
| Internal code name | Project Falcon |
| Product and website name | Smart Routing |
| Feature flag key | auto_assign_v2 |
| Predecessor | Round-Robin Assignment (auto_assign_v1) |

## Lifecycle status

- **Beta** since v3.18 ({v318_date}).
- v4.9 ({v49_date}) expanded the beta to every beta-program customer on Team or above. It is still beta.
- General availability is **not scheduled**. Smart Routing is not part of any plan and must not be sold or described as generally available.
- When it reaches GA, the target minimum plan is **Business**.

## Who can use it during beta

- Only customers enrolled in the beta program (customers.beta_program = true).
- Only on Team, Business or Enterprise. Free customers cannot join the beta program.
- Any use by a customer outside the beta program is a flag-targeting error and must be reported to the Routing team.

## GA criteria

- Assignment accuracy of at least 92% against agent re-assignments over 30 days.
- No P1 incidents for 8 consecutive weeks.
- Help Center documentation and pricing page updated on the day of GA.
