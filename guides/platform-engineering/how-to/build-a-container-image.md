---
title: Build a container image
summary: Build and run a module locally, then choose the next pipeline check.
pack: platform-engineering
kind: how-to
uses: [platform-engineering]
---

# Build a container image

Build one module into a local image and check that its real workload runs.

## Install the pack

In your repository, install Platform Engineering.

```sh
agentbundle install --pack platform-engineering
```

Use a machine with the project's container builder and runtime available. For Docker, start the daemon before asking the agent to build.

## Build the first image

Give the agent the module and a small example of work it should perform.

> Use container-image-pipeline in establish mode for the worker module. Build its image locally and run one sample job. Report the image ID, platform, exit status and result.

Name every target platform and approved registry. For an application shared across on-premises OpenShift and cloud Kubernetes, ask for one image per component and workload tests against the same published digest on each cluster profile. A vendor base is eligible wherever its package set, access and support terms fit. A web service may use a language runtime image, a scheduled job may use a small standalone executable, and a managed service may supply its own supported base. For an extensible Linux worker that needs apt and glibc, ask the agent to start with approved Ubuntu 24.04 LTS and test the package installs your users perform. Ask the agent to confirm mirror access, patch ownership and the support window for its choice. The agent uses the existing recipe or writes one if needed. It checks the build context for shared inputs, builds the image and tests it locally. You can use the local tag for another run. Registry publication needs a separately authorized workflow.

## Check what ships

Ask the agent to compare the runtime contents before and after pruning.

> Harden this worker image. Remove build-only dependencies, inspect the shipped layers and rerun the sample job on each supported platform.

Use assess mode for advisories and VEX decisions, registry mode to verify delivery from the consumer side, and upgrade mode to qualify a replacement digest and rollback. Each mode can start from your existing pipeline.

Next: [Prepare the release handoff](../reference/release-handoff.md).
