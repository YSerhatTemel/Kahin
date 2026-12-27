using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.Text;

namespace Kahin.Core
{
    /// <summary>
    /// One playtest attempt in the docs/TELEMETRY.md format (v1). The level, the seed and the
    /// moves are enough to replay the attempt exactly in C#, Python or JavaScript, so nothing
    /// else about the game needs to be logged. The browser playtest page writes the same
    /// records, and python/tools/aggregate_telemetry.py turns them into pass rates.
    /// No UnityEngine and no JSON library: in Unity, append ToJsonLine() to a file under
    /// Application.persistentDataPath.
    /// </summary>
    public class AttemptRecord
    {
        public const int Version = 1;
        public string build = "";
        public string rules = "0.1";
        public string player = "";
        public string session = "";
        public string level = "";
        public int attempt;
        public ulong seed;
        public readonly List<int[]> moves = new List<int[]>();
        public string result = "playing";
        public int movesLeft;
        public long durationMs;
        public DateTime startedAt;

        public static string StatusName(GameStatus status)
        {
            switch (status)
            {
                case GameStatus.Won: return "won";
                case GameStatus.Lost: return "lost";
                case GameStatus.Stuck: return "stuck";
                default: return "playing";
            }
        }

        /// <summary>The record as one line of JSON, in the field order of docs/TELEMETRY.md.</summary>
        public string ToJsonLine()
        {
            var sb = new StringBuilder(160 + moves.Count * 9);
            sb.Append("{\"v\":").Append(Version.ToString(CultureInfo.InvariantCulture));
            Field(sb, "build", build);
            Field(sb, "rules", rules);
            Field(sb, "player", player);
            Field(sb, "session", session);
            Field(sb, "level", level);
            sb.Append(",\"attempt\":").Append(attempt.ToString(CultureInfo.InvariantCulture));
            Field(sb, "seed", seed.ToString(CultureInfo.InvariantCulture));
            sb.Append(",\"moves\":[");
            for (int i = 0; i < moves.Count; i++)
            {
                if (i > 0) sb.Append(',');
                sb.Append('[').Append(moves[i][0].ToString(CultureInfo.InvariantCulture))
                  .Append(',').Append(moves[i][1].ToString(CultureInfo.InvariantCulture)).Append(']');
            }
            sb.Append(']');
            Field(sb, "result", result);
            sb.Append(",\"movesLeft\":").Append(movesLeft.ToString(CultureInfo.InvariantCulture));
            sb.Append(",\"durationMs\":").Append(durationMs.ToString(CultureInfo.InvariantCulture));
            Field(sb, "startedAt", startedAt.ToUniversalTime().ToString("yyyy-MM-dd'T'HH:mm:ss.fff'Z'", CultureInfo.InvariantCulture));
            sb.Append('}');
            return sb.ToString();
        }

        static void Field(StringBuilder sb, string name, string value)
        {
            sb.Append(",\"").Append(name).Append("\":\"");
            foreach (char c in value ?? "")
            {
                switch (c)
                {
                    case '"': sb.Append("\\\""); break;
                    case '\\': sb.Append("\\\\"); break;
                    case '\n': sb.Append("\\n"); break;
                    case '\r': sb.Append("\\r"); break;
                    case '\t': sb.Append("\\t"); break;
                    default:
                        if (c < ' ') sb.Append("\\u").Append(((int)c).ToString("x4", CultureInfo.InvariantCulture));
                        else sb.Append(c);
                        break;
                }
            }
            sb.Append('"');
        }
    }

    /// <summary>
    /// Records one attempt while it is played: Begin when the board appears, Played after
    /// every swap that was applied, End when the level is over (quit: true when the player
    /// leaves before the end). An attempt that never reaches End was abandoned; the browser
    /// page logs those as "quit" the next time it starts, and a Unity build should too.
    /// </summary>
    public class AttemptRecorder
    {
        readonly Stopwatch clock = new Stopwatch();

        public AttemptRecord Current { get; private set; }

        public GameState Begin(LevelData level, string player, string session, int attempt, ulong seed, string build)
        {
            GameState state = GameState.FromLevel(level, seed);
            Current = new AttemptRecord
            {
                build = build,
                player = player,
                session = session,
                level = level.id,
                attempt = attempt,
                seed = seed,
                movesLeft = state.MovesLeft,
                startedAt = DateTime.UtcNow
            };
            clock.Restart();
            return state;
        }

        public void Played(GameState state, int a, int b)
        {
            if (Current == null) throw new InvalidOperationException("call Begin first");
            Current.moves.Add(new[] { a, b });
            Current.movesLeft = state.MovesLeft;
        }

        public AttemptRecord End(GameState state, bool quit = false)
        {
            if (Current == null) throw new InvalidOperationException("call Begin first");
            AttemptRecord rec = Current;
            rec.result = quit ? "quit" : AttemptRecord.StatusName(state.Status);
            rec.movesLeft = state.MovesLeft;
            rec.durationMs = clock.ElapsedMilliseconds;
            clock.Stop();
            Current = null;
            return rec;
        }
    }
}
