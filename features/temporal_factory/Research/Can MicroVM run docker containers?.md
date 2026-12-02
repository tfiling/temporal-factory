**Yes.** It works in two ways: a microVM can **run a container image as the guest** (through a runtime), or it can **run a full Docker daemon inside the guest**. Product by product:

**Firecracker (AWS)**

- **Docker inside the guest: yes, with a custom kernel.** The sample kernel doesn't support it. One tester found Docker inside one of the VMs wouldn't start, while Weave Ignite's kernels carry patches applied on top to allow running tools like Docker and K3s inside the microVMs. BuildBuddy runs this in production: microVMs can be used to run Docker, which means that actions run on BuildBuddy can spawn Docker containers.
- **Containers as the guest: yes.** firecracker-containerd puts an agent inside the microVM that uses runC via containerd-shim-runc-v1 to create standard Linux containers within the microVM.

**Kata Containers (runs on QEMU, Cloud Hypervisor, Firecracker or Dragonball)**

- **Yes, through Docker directly.** Docker has added support for OCI-compatible runtimes in Docker Engine 23.0, so you can use `docker run --runtime io.containerd.kata.v2`.
- **Caveats:** each container runs within its own hardware isolated VM, which brings some limits compared with runc. Some older Kata versions did not support Docker or Podman, so check which version you have.

**Cloud Hypervisor**

- **Yes, usually through Kata.** Kata supports Cloud Hypervisor (default, best performance for cloud workloads), Firecracker (minimal device model, fast boot), and QEMU. Running Docker inside a Cloud Hypervisor guest works the same way as in any full Linux VM.

**Fly.io Machines (built on Firecracker)**

- **Images as the guest:** Fly doesn't run Docker containers. It uses Docker images as a packaging format.
- **Docker inside: yes.** Fly staff say You should be able to do just about anything in your machines, including running docker itself! There is an official example, fly-apps/docker-daemon.

**AWS Fargate / Lambda:** both run on Firecracker and do run container images. Neither lets you run your own Docker daemon (that part is from my own knowledge, not checked online here).

The usual problems are guest kernel config (cgroups, overlayfs, netfilter) and networking inside the guest.

**TL;DR:** Yes. Kata (on Cloud Hypervisor, Firecracker or QEMU) and firecracker-containerd run Docker/OCI containers natively. Firecracker and Fly.io can run a Docker daemon inside the guest if the kernel supports it. Managed services like Fargate and Lambda run images but won't let you run your own Docker.

### Initial instructions prompt for planning the transition to MicroVM based workers:
We have an issue where we would like to run the target repo dev env using docker but our temporal project also runs on docker and AFAIK it is problematic to run docker container indise a docker container.
  We would like to consider changing our architecture to run temporal services or at least the temporal worker using MicroVMs so we could support target projects that use docker as part of their local dev env
  See this research @"features/temporal_factory/Research/Can MicroVM run docker containers?.md" for additional context.
  I want you to plan such a transition project in a very detailed way in docs under "features/temporal_factory/Tasks/Run temporal in MicroVM" in as many md files and you would like. I expect the end result to
  include a full iplementation plan. I want you to make all of the decisions required for such project and only specify the tradeoffs and motiviations for these decisions