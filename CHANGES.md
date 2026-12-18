# Changelog

[//]: # (You should *NOT* be adding new change log entries to this file, this)
[//]: # (file is managed by towncrier. You *may* edit previous change logs to)
[//]: # (fix problems like typo corrections or such.)
[//]: # (To add a new change log entry, please see the contributing docs.)
[//]: # (WARNING: Don't drop the towncrier directive!)

[//]: # (towncrier release notes start)

## 0.13.0 (2026-12-17) {: #0.13.0 }

#### Features {: #0.13.0-feature }

- Added an exact ``version`` filter to npm package content listings, composable with package name and repository version.

---

## 0.12.1 (2026-12-17) {: #0.12.1 }

No significant changes.

---

## 0.12.0 (2026-12-14) {: #0.12.0 }

#### Bugfixes {: #0.12.0-bugfix }

- Added support for the npm registry meta endpoint ``GET <registry>/-/whoami`` to the content
  app, so clients that resolve a token identity against the published distribution URL (Artifactory,
  ``npm whoami``, ``npm access``, ``npm star``) no longer get a 404 and abort.

---

## 0.11.0 (2026-11-11) {: #0.11.0 }

#### Features {: #0.11.0-feature }

- Added Role-Based Access Control (RBAC) to all npm viewsets and the npm publish API.
  Users can now be assigned creator, owner, or viewer roles on repositories, remotes,
  and distributions. The npm publish endpoint requires ``modify_npmrepository``
  permission on the backing repository.
  [#387](https://github.com/pulp/pulp_npm/issues/387)
- Add a repository-scoped task and ``pulpcore-manager backfill_npm_manifests`` command to populate manifests, integrity and shasum for existing npm content.
  [#435](https://github.com/pulp/pulp_npm/issues/435)

#### Bugfixes {: #0.11.0-bugfix }

- Added the package name and version to registry metadata version entries.
  [#395](https://github.com/pulp/pulp_npm/issues/395)
- Serve validated npm package metadata and tarball integrity from the stored tarball, including deferred content, and reject conflicting republishes so clients resolve dependencies and verify downloads.
  [#435](https://github.com/pulp/pulp_npm/issues/435)
- Added an access policy allowing users with ``core.manage_content_labels`` to set and unset labels
  on npm package content. Previously labeling was superuser-only.
  [#441](https://github.com/pulp/pulp_npm/issues/441)

---

## 0.10.2 (2026-10-13) {: #0.10.2 }

#### Bugfixes {: #0.10.2-bugfix }

- Added an access policy allowing users with ``core.manage_content_labels`` to set and unset labels
  on npm package content. Previously labeling was superuser-only.
  [#441](https://github.com/pulp/pulp_npm/issues/441)

---

## 0.10.1 (2026-08-25) {: #0.10.1 }

No significant changes.

---

## 0.10.0 (2026-08-11) {: #0.10.0 }

#### Features {: #0.10.0-feature }

- Added Role-Based Access Control (RBAC) to all npm viewsets and the npm publish API.
  Users can now be assigned creator, owner, or viewer roles on repositories, remotes,
  and distributions. The npm publish endpoint requires ``modify_npmrepository``
  permission on the backing repository.
  [#387](https://github.com/pulp/pulp_npm/issues/387)

---

## 0.9.0 (2026-07-23) {: #0.9.0 }

#### Features {: #0.9.0-feature }

- Add more Pulp Exceptions.

---

## 0.8.0 (2026-05-12) {: #0.8.0 }

#### Bugfixes {: #0.8.0-bugfix }

- Fixed sync failure for dependencies using `~` or `||` ranges.
  [#331](https://github.com/pulp/pulp_npm/issues/331)

---

## 0.7.2 (2026-05-12) {: #0.7.2 }

No significant changes.

---

## 0.7.1 (2026-04-14) {: #0.7.1 }

#### Bugfixes {: #0.7.1-bugfix }

- Fixed sync failure for dependencies using `~` or `||` ranges.
  [#331](https://github.com/pulp/pulp_npm/issues/331)

---

## 0.7.0 (2026-03-10) {: #0.7.0 }

No significant changes.

---

## 0.6.0 (2026-02-26) {: #0.6.0 }

No significant changes.

---

## 0.5.0 (2026-01-12) {: #0.5.0 }

#### Features {: #0.5.0-feature }

- Bump pulpcore upperbound to <3.115.
- Taught synchronize task to return full serialized object of their action.

#### Bugfixes {: #0.5.0-bugfix }

- Addressed the deprecation warning of non-serializable task results.
  [#354](https://github.com/pulp/pulp_npm/issues/354)

---

## 0.4.0 (2025-08-14) {: #0.4.0 }

#### Bugfixes {: #0.4.0-bugfix }

- Fixes the name of the package when downloaded using pull-through cache.
  [#315](https://github.com/pulp/pulp_npm/issues/315)

#### Deprecations and Removals {: #0.4.0-removal }

- This release drops support for Python<3.11.

#### Misc {: #0.4.0-misc }

- 

---

## 0.3.3 (2025-04-14) {: #0.3.3 }

#### Bugfixes {: #0.3.3-bugfix }

- Fixes the name of the package when downloaded using pull-through cache.
  [#315](https://github.com/pulp/pulp_npm/issues/315)

---

## 0.3.2 (2025-03-28) {: #0.3.2 }

#### Misc {: #0.3.2-misc }

- 

---

## 0.3.1 (2025-03-27) {: #0.3.1 }

No significant changes.

---

## 0.3.0 (2025-03-21) {: #0.3.0 }

#### Features {: #0.3.0-feature }

- Enabled adding pulp-through content to a associated repository.
  [#299](https://github.com/pulp/pulp_npm/issues/299)

#### Improved Documentation {: #0.3.0-doc }

- Fixes the domain usage examples in the docs.
  [#298](https://github.com/pulp/pulp_npm/issues/298)

---

## 0.2.0 (2025-02-20) {: #0.2.0 }

#### Features {: #0.2.0-feature }

- Added pull-through cache feature.
  [#278](https://github.com/pulp/pulp_npm/issues/278)

#### Misc {: #0.2.0-misc }

- [#128](https://github.com/pulp/pulp_npm/issues/128)

---

### Bugfixes

-   Remove scheme from apache snippet
    [#8574](https://pulp.plan.io/issues/8574)
-   Adjusted the use of `dispatch` for pulpcore>=3.15. Also bumped the dependency.
    [#9533](https://pulp.plan.io/issues/9533)

---

## 0.1.0 (2025-02-14) {: #0.1.0 }

#### Features {: #0.1.0-feature }

- Bumped pulpcore compatibility to >=3.25.0,<3.40.
  [#229](https://github.com/pulp/pulp_npm/issues/229)
- Added Domains compatibility.
  [#273](https://github.com/pulp/pulp_npm/issues/273)

#### Bugfixes {: #0.1.0-bugfix }

- Fixes a sync operation demanding the remote URL when the repository already have one.
  [#275](https://github.com/pulp/pulp_npm/issues/275)
- Fixes the missing REMOTE_TYPES property of the NpmRepository class.
  [#276](https://github.com/pulp/pulp_npm/issues/276)

#### Misc {: #0.1.0-misc }

- [#268](https://github.com/pulp/pulp_npm/issues/268)

---

## 0.1.0a4 (2022-06-27)

### Bugfixes

-   Remove scheme from apache snippet
    [#8574](https://pulp.plan.io/issues/8574)
-   Adjusted the use of `dispatch` for pulpcore>=3.15. Also bumped the dependency.
    [#9533](https://pulp.plan.io/issues/9533)

---

## 0.1.0a3 (2021-03-17)

No significant changes.

---

## 0.1.0a2 (2020-11-25)

No significant changes.

---

## 0.1.0a1 (2020-11-18)

### Features

-   Download a package with its dependencies
    [#6004](https://pulp.plan.io/issues/6004)
