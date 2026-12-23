# Retired apps

For operating documents, read this when the app, or one environment of it, is stopped or about to be. The project record uses only the **Restart** part. The stranger's job changes: know what is still alive, bring the app back, or close it for good without losing data. Put the answers in the Operations file under the headings below, and what is still paid for in Assets.

Keep the existing deploy and rollback steps, with one line above each: "Stopped since DATE. Do not run this to bring the app back; follow Restart first."

## Questions

**Current state**
- What is stopped, since when, and how was that seen? Name each service, scheduled job, workflow and monitor separately.
- What still runs, costs money, renews or sends alerts?
- What still calls this app, and what happens there while it is off? Include the owner's other apps and installed store versions.
- When people used or paid for it: who was told, and what happened to subscriptions, refunds and their data?

**Data left**
- Where is each copy of the data, and until when is it kept?
- When was the last backup, which run record shows that it finished, and which data stores does it leave out?
- What was written after that backup, and where does it exist?
- Which key opens the backup, and who confirmed holding it, when?
- Which other apps or environments use the same database, volume, bucket, key or account?

**Restart** and **Close for good:** one procedure each, as below.

Always spend a step 4 question on the backup key and one on what is still paid for.

## Shared parts

Before a procedure stops or deletes a database, volume, bucket, key or account, it lists every app and environment that uses it. When another one does, leave it running and remove only this app's part. When that is unknown, leave it alone.

## Restart

Starting old software on old data can destroy it. Before writing the steps, read everything that runs at startup, on a schedule, from a queue or inside the database, and state what each would do after the time spent stopped:

- delete or expire data by age
- send queued or overdue messages
- charge, renew or cancel
- migrate the database

Then write the steps in this order:

1. See that automatic deploys and outside callers are off.
2. Copy the data while everything is stopped. If the host has no volume snapshot, start only the database and dump it.
3. Turn off each job above in a way that does not itself start the app, or record that the **owner** accepted its effect.
4. Start the database and check it, then the app and check it.
5. Start workers and schedules, and reconnect automatic deploys last.

## Close for good

Deletion is the owner's to run. Write it in this order, each step with the check that allows the next:

1. Disconnect automatic deploys, schedules and outside callers, and see that none is left.
2. Stop everything that writes: app, workers and other apps that use this data. Leave the database running.
3. Take a final backup of **every** data store: databases, files and queues. Keep it outside the hosting account being closed. If the app's own backup job needs the app running, copy the data directly instead, because starting the app follows Restart. Then stop the database.
4. **Restore that backup** somewhere separate, using the key as its holder keeps it, and compare the data.
5. Delete the live data.
6. See that the backup and its key are readable without the hosting account, then cancel hosting and paid services.
7. Delete the last backup and its key only on the date the owner chose, last of all.

Until that restore has a run record, write above the procedure that nothing may be deleted or cancelled: live data, backups, the backup key, or the hosting that holds them. An existing shutdown document that deletes earlier than this is a wrong line. Report it above the table in the Map step of operations.md.

## Stopping it for the owner

Stopping is the owner's to run. If they ask you to do it, show the exact commands and wait for approval, then:

1. Read the project's name and environment from the service itself and compare them with what was approved. Stop there on any difference.
2. List each data store and see that it survives a stop. Without that, or without a finished backup of it, get the owner's word before going on. Check that the command stops the service and does not delete it.
3. Disconnect automatic deploys, schedules and outside callers, including those in other repositories, and see that none is left. Turn off wake-on-request if the host has it.
4. Stop the services one at a time. After every command, successful or not, read the actual state. A command can report failure after it worked, so read before running anything twice.
5. Finish by showing that each service is stopped and each data store still exists.
