# Public release readiness

The first proposed public milestone is a contributor preview of the offline tools, synthetic workbench, and reviewed research. The [fidelity gates](../research/virt/FIDELITY-GATES.md) define which emulator behaviors have evidence today.

## Before publication

| Open item | Evidence to record |
|---|---|
| Project license | Maintainer decision on the license and scope, with corresponding notices and package metadata. Track in [SDK-014](https://github.com/zachshallbetter/bc250-platform/issues/65). |
| Third-party material | A redistribution disposition for each included artifact category. Review the [board source registry](../research/board/sources.json), board excerpts, firmware-derived workbench profiles and research exports, external code and patches, and visual assets. Record permission, an applicable license, or what to exclude. |
| Public repository surface | Review the exact tree and history proposed for publication for credentials, personal or machine identifiers, private links, and restricted content. If changing the visibility of this repository, review the other refs, issues, PRs, release assets, wiki, and available Actions logs or artifacts as well. |
| First-run verification | Run the README quickstart and both Python suites on the exact candidate revision. Verify public-facing links and check that the security reporting route is enabled and visible to an outside reader. |
| Publication decision | After the review, decide whether to publish this repository or create a public repository from a reviewed snapshot. Identify the commit, included files, and retained history in the release record. |

## Artifact boundary

Keep original firmware and boardview files, private captures, and sensitive hardware logs in private storage. Review generated or derived data on its own merits before publishing. The [licensing policy](LICENSING.md) and [workbench storage policy](CLOUD-WORKBENCH.md#storage-policy) describe the existing controls.
