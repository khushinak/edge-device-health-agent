# Edge Device Maintenance Runbook

A short, local knowledge base for the field. The agent searches this file with
the `troubleshooting_guide` tool; nothing here is sent to a cloud service.

## Disk almost full

When the system drive is above 85% used, the device can fail to write logs or
install updates. First run Disk Cleanup (`cleanmgr /sageset:1` once, then
`cleanmgr /sagerun:1`) and empty the temp folder (`%TEMP%`). Then look for
large files in the Downloads folder and the Recycle Bin. If usage stays above
90% after cleanup, schedule a storage upgrade or offload recorded data.

## High memory usage

When memory is above 90% used, the device may start paging to disk and become
slow. Check which programs use the most memory (Task Manager, or
`tasklist /fo table /nh | sort /r /+65`) and restart the largest one if it is
not critical. Long-running services with steadily growing memory may have a
leak: restart them during a maintenance window and report it to the vendor.

## High CPU or slow device

CPU usage that stays above 90% means work is queuing. Find the busiest process
in Task Manager, check that no Windows Update or backup is running, and
restart stuck services (`Restart-Service <name>` in an admin PowerShell). If
the device stays slow, check the temperature section: CPUs slow themselves
down when they overheat.

## Overheating

Most CPUs throttle above about 85 C and shut down near 100 C. Check that vents
are not blocked and fans are spinning. Move the device out of direct sun or
enclosed cabinets. Sustained temperatures above 80 C should be logged and
reported, as they shorten hardware life.

## Device not connecting to the network

Confirm the cable or Wi-Fi link is up, then check that the device has an IP
address (`ipconfig`). Try `ipconfig /release` and `ipconfig /renew`, then
`ipconfig /flushdns`, before rebooting the whole device. Edge
workloads such as local AI inference keep working offline; only sync and
remote management need the network.

## Routine health check

Once per visit, record CPU load, memory, disk usage, temperature and uptime.
An uptime of only a few minutes on a device that should run continuously
means it rebooted unexpectedly: check power and the System log in Event
Viewer (`eventvwr.msc`).
