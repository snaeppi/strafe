# Reference recordings from a real CS:S server

`data/` holds tick-by-tick recordings of a scripted player on Valve's dedicated server, on a test map of
our own (`geometry.txt`). `reference_compare` replays the same input through `step()`:

    reference_compare reference                    # table of all recordings, also CTest `reference`
    reference_compare reference surf-surf-ride     # plus every differing tick of one recording

`run` columns never look back at the server, `tick` columns restart from the server's state every tick,
so `first` names the tick that made the error. `data/server.txt` lists server version and settings.

To record again (needs Docker, about 3 GB, downloads with an anonymous Steam login):

    plugin/setup.sh                                                    # once, and after changing geometry.txt
    mkdir -p work && python3 plugin/scenarios.py > work/jobs.txt
    plugin/run.sh bhop_probe work/jobs.txt work/out                    # real time, about 20 minutes
    python3 plugin/collect.py work/out data

Everything downloaded is in `server/`. Delete that folder and the image `bhop-ref-srcds32` to undo it.
