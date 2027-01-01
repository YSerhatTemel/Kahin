using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.Json;
using System.Threading.Tasks;
using Kahin.Agents;
using Kahin.Core;

namespace Kahin.Runner
{
    /// <summary>
    /// Headless batch runner: every agent plays every level many times, in parallel.
    ///
    ///   dotnet run -c Release --project Kahin.Runner -- --agents random,greedy,mcts200 --runs 100
    ///   dotnet run -c Release --project Kahin.Runner -- --bench
    ///
    /// Writes &lt;out&gt;-runs.csv and &lt;out&gt;-summary.csv with the same columns as
    /// python/kahin/runner.py. Game seeds depend only on level id and run number, so every
    /// agent sees the same starting boards, and the random/greedy rows match Python exactly.
    /// </summary>
    public static class Program
    {
        static readonly JsonSerializerOptions JsonOptions = new JsonSerializerOptions
        {
            IncludeFields = true,
            PropertyNameCaseInsensitive = true
        };

        sealed class RunRecord
        {
            public string Level;
            public string Agent;
            public int Run;
            public ulong GameSeed;
            public bool Won;
            public string Status;
            public int MovesTotal;
            public int MovesUsed;
            public int MovesLeft;
            public double Progress;
            public int Waves;
            public int TilesCleared;
            public int SpecialsCreated;
            public int SpecialsTriggered;
            public int Shuffles;
            public double Seconds;
        }

        public static int Main(string[] args)
        {
            string levelsDir = null;
            string only = "";
            string agentList = "random,greedy";
            int runs = 50;
            int threads = Environment.ProcessorCount;
            string outPrefix = null;
            bool bench = false;
            for (int i = 0; i < args.Length; i++)
            {
                string a = args[i];
                string next = i + 1 < args.Length ? args[i + 1] : null;
                switch (a)
                {
                    case "--levels": levelsDir = next; i++; break;
                    case "--only": only = next; i++; break;
                    case "--agents": agentList = next; i++; break;
                    case "--runs": runs = int.Parse(next, CultureInfo.InvariantCulture); i++; break;
                    case "--threads": threads = int.Parse(next, CultureInfo.InvariantCulture); i++; break;
                    case "--out": outPrefix = next; i++; break;
                    case "--bench": bench = true; break;
                    case "-h":
                    case "--help":
                        PrintHelp();
                        return 0;
                    default:
                        Console.Error.WriteLine("unknown argument: " + a);
                        PrintHelp();
                        return 2;
                }
            }

            levelsDir = levelsDir ?? FindUp("levels");
            if (levelsDir == null || !Directory.Exists(levelsDir))
            {
                Console.Error.WriteLine("levels folder not found; pass --levels <folder>");
                return 2;
            }
            string repoRoot = Path.GetDirectoryName(Path.GetFullPath(levelsDir).TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar));
            outPrefix = outPrefix ?? Path.Combine(repoRoot, "results", "cs");

            List<LevelData> levels = LoadLevels(levelsDir, only);
            if (levels.Count == 0)
            {
                Console.Error.WriteLine("no levels" + (only.Length > 0 ? " " + only : "") + " in " + levelsDir);
                return 2;
            }
            Console.WriteLine("levels: " + string.Join(", ", levels.Select(l => l.id)));

            if (bench)
            {
                Bench(levels);
                return 0;
            }

            string[] agents = agentList.Split(new[] { ',' }, StringSplitOptions.RemoveEmptyEntries).Select(s => s.Trim()).ToArray();
            var tasks = new List<(LevelData level, string agent, int run)>();
            foreach (string agent in agents)
            {
                foreach (LevelData level in levels)
                {
                    for (int r = 0; r < runs; r++) tasks.Add((level, agent, r));
                }
            }

            var results = new RunRecord[tasks.Count];
            var total = Stopwatch.StartNew();
            int done = 0;
            Parallel.For(0, tasks.Count, new ParallelOptions { MaxDegreeOfParallelism = threads }, t =>
            {
                results[t] = Play(tasks[t].level, tasks[t].agent, tasks[t].run);
                int d = System.Threading.Interlocked.Increment(ref done);
                if (d % 500 == 0) Console.WriteLine("  " + d + " / " + tasks.Count + " games");
            });
            Console.WriteLine(tasks.Count + " games in " + total.Elapsed.TotalSeconds.ToString("F1", CultureInfo.InvariantCulture) + " s");

            string dir = Path.GetDirectoryName(Path.GetFullPath(outPrefix));
            if (!string.IsNullOrEmpty(dir)) Directory.CreateDirectory(dir);
            WriteRuns(outPrefix + "-runs.csv", results);
            List<string[]> summary = Summarize(results);
            WriteSummary(outPrefix + "-summary.csv", summary);
            Console.WriteLine("wrote " + outPrefix + "-runs.csv and -summary.csv");
            Console.WriteLine(string.Format(CultureInfo.InvariantCulture, "{0,-6} {1,-10} {2,6} {3,6} {4,6}", "level", "agent", "win", "prog", "best5"));
            foreach (string[] s in summary)
            {
                Console.WriteLine(string.Format(CultureInfo.InvariantCulture, "{0,-6} {1,-10} {2,6} {3,6} {4,6}", s[0], s[1], s[3], s[6], s[7]));
            }
            return 0;
        }

        static void PrintHelp()
        {
            Console.WriteLine("Kahin.Runner [--levels DIR] [--only L01,L02] [--agents random,greedy,mcts200] [--runs 50]");
            Console.WriteLine("             [--threads N] [--out results/cs] [--bench]");
        }

        /// <summary>Looks for a folder from the working directory and the program folder upward.</summary>
        static string FindUp(string name)
        {
            foreach (string start in new[] { Directory.GetCurrentDirectory(), AppContext.BaseDirectory })
            {
                var dir = new DirectoryInfo(start);
                while (dir != null)
                {
                    string candidate = Path.Combine(dir.FullName, name);
                    if (Directory.Exists(candidate) && Directory.GetFiles(candidate, "*.json").Length > 0) return candidate;
                    dir = dir.Parent;
                }
            }
            return null;
        }

        static List<LevelData> LoadLevels(string dir, string only)
        {
            var keep = new HashSet<string>(only.Split(new[] { ',' }, StringSplitOptions.RemoveEmptyEntries));
            var levels = new List<LevelData>();
            foreach (string path in Directory.GetFiles(dir, "*.json").OrderBy(p => p, StringComparer.Ordinal))
            {
                LevelData level = JsonSerializer.Deserialize<LevelData>(File.ReadAllText(path), JsonOptions);
                if (keep.Count > 0 && !keep.Contains(level.id)) continue;
                level.Validate();
                levels.Add(level);
            }
            return levels;
        }

        static RunRecord Play(LevelData level, string agentSpec, int run)
        {
            ulong gameSeed = Seeds.Derive(Seeds.Fnv1a64(level.id), run);
            ulong agentSeed = Seeds.Derive(Seeds.Fnv1a64(level.id + "/" + agentSpec), run);
            GameState st = GameState.FromLevel(level, gameSeed);
            IAgent agent = AgentFactory.Create(agentSpec, agentSeed);
            var sw = Stopwatch.StartNew();
            while (st.Status == GameStatus.Playing) st.ApplyMove(agent.ChooseMove(st));
            return new RunRecord
            {
                Level = level.id,
                Agent = agentSpec,
                Run = run,
                GameSeed = gameSeed,
                Won = st.Status == GameStatus.Won,
                Status = st.Status.ToString().ToLowerInvariant(),
                MovesTotal = st.MovesTotal,
                MovesUsed = st.MovesUsed,
                MovesLeft = st.MovesLeft,
                Progress = st.ProgressFraction(),
                Waves = st.TotalWaves,
                TilesCleared = st.TotalTilesCleared,
                SpecialsCreated = st.TotalSpecialsCreated,
                SpecialsTriggered = st.TotalSpecialsTriggered,
                Shuffles = st.Shuffles,
                Seconds = sw.Elapsed.TotalSeconds
            };
        }

        static string F(double v, int digits)
        {
            return Math.Round(v, digits).ToString(CultureInfo.InvariantCulture);
        }

        static void WriteRuns(string path, RunRecord[] rows)
        {
            var sb = new StringBuilder();
            sb.Append("level,agent,run,game_seed,won,status,moves_total,moves_used,moves_left,progress,waves,tiles_cleared,specials_created,specials_triggered,shuffles,seconds\n");
            foreach (RunRecord r in rows)
            {
                sb.Append(r.Level).Append(',').Append(r.Agent).Append(',').Append(r.Run).Append(',')
                  .Append(r.GameSeed.ToString(CultureInfo.InvariantCulture)).Append(',').Append(r.Won ? 1 : 0).Append(',')
                  .Append(r.Status).Append(',').Append(r.MovesTotal).Append(',').Append(r.MovesUsed).Append(',')
                  .Append(r.MovesLeft).Append(',').Append(F(r.Progress, 4)).Append(',').Append(r.Waves).Append(',')
                  .Append(r.TilesCleared).Append(',').Append(r.SpecialsCreated).Append(',').Append(r.SpecialsTriggered).Append(',')
                  .Append(r.Shuffles).Append(',').Append(F(r.Seconds, 3)).Append('\n');
            }
            File.WriteAllText(path, sb.ToString());
        }

        /// <summary>Per (level, agent). best5 = the best 5% of runs ranked by (won, fewest moves,
        /// most progress), as in Kristensen et al. Same formulas as python/kahin/runner.py.</summary>
        static List<string[]> Summarize(RunRecord[] rows)
        {
            var output = new List<string[]>();
            var groups = rows.GroupBy(r => (r.Level, r.Agent))
                             .OrderBy(g => g.Key.Level, StringComparer.Ordinal)
                             .ThenBy(g => g.Key.Agent, StringComparer.Ordinal);
            foreach (var g in groups)
            {
                List<RunRecord> rs = g.ToList();
                int n = rs.Count;
                List<RunRecord> wins = rs.Where(r => r.Won).ToList();
                List<RunRecord> ranked = rs.OrderBy(r => r.Won ? 0 : 1).ThenBy(r => r.MovesUsed).ThenByDescending(r => r.Progress).ToList();
                int k = Math.Max(1, (int)Math.Ceiling(0.05 * n));
                List<RunRecord> top = ranked.Take(k).ToList();
                output.Add(new[]
                {
                    g.Key.Level,
                    g.Key.Agent,
                    n.ToString(CultureInfo.InvariantCulture),
                    F(wins.Count / (double)n, 4),
                    F(rs.Average(r => r.MovesUsed), 3),
                    wins.Count > 0 ? F(wins.Average(r => r.MovesLeft), 3) : "",
                    F(rs.Average(r => r.Progress), 4),
                    F(top.Average(r => r.MovesUsed), 3),
                    F(top.Average(r => r.Progress), 4)
                });
            }
            return output;
        }

        static void WriteSummary(string path, List<string[]> summary)
        {
            var sb = new StringBuilder();
            sb.Append("level,agent,runs,win_rate,mean_moves_used,mean_moves_left_on_win,mean_progress,best5_moves_used,best5_progress\n");
            foreach (string[] s in summary) sb.Append(string.Join(",", s)).Append('\n');
            File.WriteAllText(path, sb.ToString());
        }

        /// <summary>Single-thread speed of the core: random play on every level.</summary>
        static void Bench(List<LevelData> levels)
        {
            long moves = 0;
            int games = 0;
            var sw = Stopwatch.StartNew();
            while (sw.Elapsed.TotalSeconds < 5.0)
            {
                foreach (LevelData level in levels)
                {
                    GameState st = GameState.FromLevel(level, (ulong)(games + 1));
                    var agent = new RandomAgent((ulong)(games + 7));
                    while (st.Status == GameStatus.Playing)
                    {
                        st.ApplyMove(agent.ChooseMove(st));
                        moves++;
                    }
                    games++;
                }
            }
            double s = sw.Elapsed.TotalSeconds;
            Console.WriteLine(string.Format(CultureInfo.InvariantCulture,
                "{0} games, {1} moves in {2:F1} s: {3:F0} moves/s, {4:F0} games/s (one thread, random agent, includes move generation)",
                games, moves, s, moves / s, games / s));
        }
    }
}
