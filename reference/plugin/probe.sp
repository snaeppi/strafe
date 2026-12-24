// Replays scripted per-tick input on a bot and logs the player state after every tick.
//
// Jobs come from addons/sourcemod/data/probe/jobs.txt, one directive per line:
//   scenario <name>                 starts a scenario, output goes to data/probe/<name>.csv
//   cvar <name> <value>             set before the scenario starts
//   stamina <0|1>                   0 clears stamina before every tick, as bhop servers do
//   interval <seconds>              tick length the movement code sees (the server itself stays at 0.015)
//   start <x> <y> <z> <vx> <vy> <vz> <settle ticks>
//   tick <yaw> <pitch> <forward> <side> <buttons>   buttons: 1 jump, 2 duck, 4 walk
//   trace <ax> <ay> <az> <bx> <by> <bz> <hull height>   sweeps a 32x32 hull (0 = point)
// The server quits after the last job.
//
// The subject is a plain fake client, not a CS bot: CS bots crouch by themselves in every jump. Nothing
// runs commands for a plain fake client, so the plugin calls PlayerRunCommand on it whenever a CS bot
// parked in the spawn room runs its own, once per server tick.
#include <sourcemod>
#include <sdktools>
#include <cstrike>
#include <dhooks>

#pragma semicolon 1
#pragma newdecls required

ArrayList g_jobs;
int g_line;
int g_subject;
Handle g_runCommand;
Address g_intervalAddress;
float g_interval = 0.015;
DynamicHook g_hook;
File g_out;
char g_name[64];
bool g_running;
bool g_inOurCall;
int g_foreignCalls;
bool g_noStamina;
int g_settle;
int g_row;
float g_origin[3];
float g_velocity[3];
float g_after[3];
int g_input[5];
float g_yaw, g_pitch;

public Plugin myinfo = { name = "probe", author = "bhop reference", version = "1" };

public void OnPluginStart()
{
    HookEvent("player_death", OnDeath);
    GameData data = new GameData("sdktools.games");
    int offset = data.GetOffset("PlayerRunCmd");
    delete data;
    if (offset == -1) SetFailState("no PlayerRunCmd offset");
    data = new GameData("probe.games");
    g_intervalAddress = data.GetAddress("gpGlobals") + view_as<Address>(data.GetOffset("interval_per_tick"));
    delete data;
    g_hook = new DynamicHook(offset, HookType_Entity, ReturnType_Void, ThisPointer_CBaseEntity);
    g_hook.AddParam(HookParamType_Int);
    g_hook.AddParam(HookParamType_Int);
    StartPrepSDKCall(SDKCall_Player);
    PrepSDKCall_SetVirtual(offset);
    PrepSDKCall_AddParameter(SDKType_PlainOldData, SDKPass_Plain);
    PrepSDKCall_AddParameter(SDKType_PlainOldData, SDKPass_Plain);
    g_runCommand = EndPrepSDKCall();
}

public void OnMapStart()
{
    g_subject = 0;
    g_line = 0;
    g_running = false;
    char path[PLATFORM_MAX_PATH];
    BuildPath(Path_SM, path, sizeof(path), "data/probe/jobs.txt");
    File file = OpenFile(path, "r");
    if (file == null) { PrintToServer("PROBE no jobs"); return; }
    g_jobs = new ArrayList(ByteCountToCells(160));
    char line[160];
    while (file.ReadLine(line, sizeof(line))) {
        TrimString(line);
        if (line[0]) g_jobs.PushString(line);
    }
    delete file;
    PrintToServer("PROBE %d job lines, tick interval %.9f", g_jobs.Length, GetTickInterval());
    float interval = LoadFromAddress(g_intervalAddress, NumberType_Int32);
    if (interval != GetTickInterval()) SetFailState("interval_per_tick is not where expected, read %f", interval);
    CreateTimer(3.0, Begin, _, TIMER_FLAG_NO_MAPCHANGE);
}

public Action Begin(Handle timer)
{
    ServerCommand("bot_add_ct");
    CreateTimer(0.5, FindBot, _, TIMER_REPEAT | TIMER_FLAG_NO_MAPCHANGE);
    return Plugin_Stop;
}

public Action FindBot(Handle timer)
{
    for (int i = 1; i <= MaxClients; i++) {
        if (!IsClientInGame(i) || GetClientTeam(i) < 2) continue;
        g_hook.HookEntity(Hook_Pre, i, OnBotRunCommand);
        CreateTimer(0.5, MakeSubject, _, TIMER_FLAG_NO_MAPCHANGE);
        return Plugin_Stop;
    }
    return Plugin_Continue;
}

// The bot runs one command per server tick. Run one on the subject inside that call, with the same
// arguments. OnPlayerRunCmd then replaces the content with the scripted input.
MRESReturn OnBotRunCommand(int bot, DHookParam params)
{
    if (g_subject == 0) return MRES_Ignored;
    float o[3];
    GetEntPropVector(g_subject, Prop_Data, "m_vecAbsOrigin", o);
    if (g_running && GetVectorDistance(o, g_after) != 0.0) PrintToServer("PROBE ERROR moved between ticks in %s row %d", g_name, g_row);
    float serverInterval = GetTickInterval();
    StoreToAddress(g_intervalAddress, g_interval, NumberType_Int32);
    g_inOurCall = true;
    SDKCall(g_runCommand, g_subject, params.Get(1), params.Get(2));
    g_inOurCall = false;
    StoreToAddress(g_intervalAddress, serverInterval, NumberType_Int32);
    return MRES_Ignored;
}

public Action MakeSubject(Handle timer)
{
    int client = CreateFakeClient("subject");
    ChangeClientTeam(client, CS_TEAM_CT);
    SetEntProp(client, Prop_Send, "m_iClass", 5);
    CS_RespawnPlayer(client);
    for (int slot = 0; slot < 5; slot++) {
        int weapon;
        while ((weapon = GetPlayerWeaponSlot(client, slot)) != -1) {
            RemovePlayerItem(client, weapon);
            AcceptEntityInput(weapon, "Kill");
        }
    }
    EquipPlayerWeapon(client, GivePlayerItem(client, "weapon_knife"));
    SetEntProp(client, Prop_Data, "m_takedamage", 0);
    DumpCvars();
    PrintToServer("PROBE subject %d alive %d team %d", client, IsPlayerAlive(client), GetClientTeam(client));
    // Movement input is ignored during the first 200 ticks of a map.
    CreateTimer(3.0, StartJobs, client, TIMER_FLAG_NO_MAPCHANGE);
    return Plugin_Stop;
}

public Action StartJobs(Handle timer, int client)
{
    g_subject = client;
    return Plugin_Stop;
}

public void OnDeath(Event event, const char[] name, bool silent)
{
    if (GetClientOfUserId(event.GetInt("userid")) == g_subject) PrintToServer("PROBE ERROR died in %s row %d", g_name, g_row);
}

void DumpCvars()
{
    char path[PLATFORM_MAX_PATH], name[128], value[128];
    BuildPath(Path_SM, path, sizeof(path), "data/probe/cvars.txt");
    File file = OpenFile(path, "w");
    file.WriteLine("tick_interval %.9f", GetTickInterval());
    bool isCommand; int flags;
    Handle it = FindFirstConCommand(name, sizeof(name), isCommand, flags);
    do {
        if (isCommand) continue;
        if (StrContains(name, "sv_") != 0 && StrContains(name, "mp_") != 0 && StrContains(name, "bot_") != 0) continue;
        if (flags & FCVAR_PROTECTED) continue;
        FindConVar(name).GetString(value, sizeof(value));
        file.WriteLine("%s \"%s\"", name, value);
    } while (FindNextConCommand(it, name, sizeof(name), isCommand, flags));
    delete it;
    delete file;
}

bool NoPlayers(int entity, int mask) { return entity == 0 || entity > MaxClients; }

void Trace(const char[][] w)
{
    float a[3], b[3], mins[3], maxs[3], end[3], normal[3];
    for (int i = 0; i < 3; i++) { a[i] = StringToFloat(w[1 + i]); b[i] = StringToFloat(w[4 + i]); }
    float height = StringToFloat(w[7]);
    if (height > 0.0) {
        mins[0] = mins[1] = -16.0;
        maxs[0] = maxs[1] = 16.0;
        maxs[2] = height;
    }
    TR_TraceHullFilter(a, b, mins, maxs, MASK_PLAYERSOLID, NoPlayers);
    TR_GetEndPosition(end);
    TR_GetPlaneNormal(null, normal);
    g_out.WriteLine("%s,%s,%s,%s,%s,%s,%s,%.8f,%.6f,%.6f,%.6f,%.8f,%.8f,%.8f,%d,%d",
        w[1], w[2], w[3], w[4], w[5], w[6], w[7], TR_GetFraction(), end[0], end[1], end[2],
        normal[0], normal[1], normal[2], TR_StartSolid(), TR_AllSolid());
}

// Runs directives until the next tick of input. Returns false when there is none.
bool Advance()
{
    char line[160], w[10][32];
    while (g_line < g_jobs.Length) {
        g_jobs.GetString(g_line++, line, sizeof(line));
        int n = ExplodeString(line, " ", w, sizeof(w), sizeof(w[]));
        if (StrEqual(w[0], "tick")) {
            g_yaw = StringToFloat(w[1]);
            g_pitch = StringToFloat(w[2]);
            for (int i = 0; i < 3; i++) g_input[i] = StringToInt(w[3 + i]);
            return true;
        }
        if (StrEqual(w[0], "scenario")) {
            char path[PLATFORM_MAX_PATH];
            strcopy(g_name, sizeof(g_name), w[1]);
            BuildPath(Path_SM, path, sizeof(path), "data/probe/out/%s.csv", w[1]);
            delete g_out;
            g_out = OpenFile(path, "w");
            g_row = 0;
        } else if (StrEqual(w[0], "cvar")) {
            ConVar cvar = FindConVar(w[1]);
            if (cvar == null) { PrintToServer("PROBE ERROR no cvar %s", w[1]); continue; }
            cvar.Flags &= ~(FCVAR_NOTIFY | FCVAR_CHEAT);
            cvar.SetString(w[2]);
        } else if (StrEqual(w[0], "stamina")) {
            g_noStamina = StringToInt(w[1]) == 0;
        } else if (StrEqual(w[0], "interval")) {
            g_interval = StringToFloat(w[1]);
        } else if (StrEqual(w[0], "start")) {
            for (int i = 0; i < 3; i++) { g_origin[i] = StringToFloat(w[1 + i]); g_velocity[i] = StringToFloat(w[4 + i]); }
            g_settle = StringToInt(w[7]);
            g_out.WriteLine("tick,yaw,pitch,forward,side,buttons,x,y,z,vx,vy,vz,ground,flags,ducked,ducking,ducktime,stamina,viewz,hullz,maxspeed,basex,basey,basez,fall,velmod,waterlevel,servertick");
            return true;
        } else if (StrEqual(w[0], "trace")) {
            Trace(w);
        } else {
            PrintToServer("PROBE ERROR bad line %d words %d: %s", g_line, n, line);
        }
    }
    return false;
}

public Action OnPlayerRunCmd(int client, int &buttons, int &impulse, float vel[3], float angles[3], int &weapon)
{
    if (client != g_subject) return Plugin_Continue;
    if (!g_inOurCall) { g_foreignCalls++; return Plugin_Handled; }
    buttons = 0;
    impulse = 0;
    weapon = 0;
    vel[0] = vel[1] = vel[2] = 0.0;
    if (g_settle == 0) {
        g_yaw = g_pitch = 0.0;
        g_input[0] = g_input[1] = g_input[2] = 0;
        g_running = Advance();
        if (!g_running) {
            delete g_out;
            PrintToServer("PROBE DONE, blocked %d commands that were not ours", g_foreignCalls);
            g_subject = 0;
            ServerCommand("quit");
            return Plugin_Changed;
        }
        // A fresh start: rest at the start position first, so every scenario begins from the same state.
        if (g_settle > 0) TeleportEntity(client, g_origin, view_as<float>({0.0, 0.0, 0.0}), view_as<float>({0.0, 0.0, 0.0}));
    }
    if (g_settle > 0) {
        g_settle--;
        g_running = false;
        if (g_settle == 0) {
            SetEntPropFloat(client, Prop_Send, "m_flStamina", 0.0);
            TeleportEntity(client, g_origin, NULL_VECTOR, g_velocity);
            g_running = true;
        }
    }
    if (g_noStamina) SetEntPropFloat(client, Prop_Send, "m_flStamina", 0.0);
    angles[0] = g_pitch;
    angles[1] = g_yaw;
    angles[2] = 0.0;
    vel[0] = 400.0 * g_input[0];
    vel[1] = 400.0 * g_input[1];
    if (g_input[0] > 0) buttons |= IN_FORWARD;
    if (g_input[0] < 0) buttons |= IN_BACK;
    if (g_input[1] > 0) buttons |= IN_MOVERIGHT;
    if (g_input[1] < 0) buttons |= IN_MOVELEFT;
    if (g_input[2] & 1) buttons |= IN_JUMP;
    if (g_input[2] & 2) buttons |= IN_DUCK;
    if (g_input[2] & 4) buttons |= IN_SPEED;
    return Plugin_Changed;
}

public void OnPlayerRunCmdPost(int client, int buttons, int impulse, const float vel[3], const float angles[3])
{
    if (client != g_subject || !g_running || !g_inOurCall) return;
    float o[3], v[3], view[3], maxs[3], base[3];
    GetEntPropVector(client, Prop_Data, "m_vecAbsOrigin", o);
    g_after = o;
    GetEntPropVector(client, Prop_Data, "m_vecAbsVelocity", v);
    GetEntPropVector(client, Prop_Data, "m_vecBaseVelocity", base);
    GetEntPropVector(client, Prop_Data, "m_vecViewOffset", view);
    GetEntPropVector(client, Prop_Send, "m_vecMaxs", maxs);
    char a[256], b[256];
    FormatEx(a, sizeof(a), "%d,%.6f,%.6f,%d,%d,%d,%.6f,%.6f,%.6f,%.6f,%.6f,%.6f,%d,%d,%d,%d", g_row++,
        g_yaw, g_pitch, g_input[0], g_input[1], g_input[2], o[0], o[1], o[2], v[0], v[1], v[2],
        GetEntPropEnt(client, Prop_Send, "m_hGroundEntity"), GetEntityFlags(client),
        GetEntProp(client, Prop_Send, "m_bDucked"), GetEntProp(client, Prop_Send, "m_bDucking"));
    FormatEx(b, sizeof(b), "%.6f,%.6f,%.6f,%.3f,%.3f,%.6f,%.6f,%.6f,%.6f,%.6f,%d,%d",
        GetEntPropFloat(client, Prop_Send, "m_flDucktime"), GetEntPropFloat(client, Prop_Send, "m_flStamina"),
        view[2], maxs[2], GetEntPropFloat(client, Prop_Send, "m_flMaxspeed"),
        base[0], base[1], base[2],
        GetEntPropFloat(client, Prop_Send, "m_flFallVelocity"), GetEntPropFloat(client, Prop_Send, "m_flVelocityModifier"),
        GetEntProp(client, Prop_Data, "m_nWaterLevel"), GetGameTickCount());
    g_out.WriteLine("%s,%s", a, b);
}
