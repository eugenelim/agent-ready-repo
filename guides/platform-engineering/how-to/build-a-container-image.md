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

Tell the agent whether the image serves a fixed workload or provides a general-purpose environment. For a development worker, ask it to compare supported Ubuntu LTS and Debian bases using the package installs and native modules your jobs require. The agent uses the existing recipe or writes one if needed. It checks the build context for shared inputs, builds the image and tests it locally. You can use the local tag for another run. Registry publication needs a separately authorized workflow.

## Check what ships

Ask the agent to compare the runtime contents before and after pruning.

> Harden this worker image. Remove build-only dependencies, inspect the shipped layers and rerun the sample job on each supported platform.

Use assess mode for advisories and VEX decisions, registry mode to verify delivery from the consumer side, and upgrade mode to qualify a replacement digest and rollback. Each mode can start from your existing pipeline.

Next: [Prepare the release handoff](../reference/release-handoff.md).
