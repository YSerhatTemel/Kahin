using System.Collections.Generic;
using System.Globalization;
using System.Text.Json;
using Kahin.Agents;
using Kahin.Core;
using Xunit;

namespace Kahin.Tests
{
    /// <summary>
    /// Replays the golden files made by the Python reference (python/tools/make_golden.py).
    /// If one fails, the message names the scenario or step where C# and Python differ;
    /// docs/RULES.md says which one is right.
    /// </summary>
    public class GoldenTests
    {
        // Counter order (GameState.Counters): movesLeft, movesUsed, status, boxes, stones, ice,
        // waves, tiles, specialsCreated, specialsTriggered, shuffles, cleared[0..5].

        public static IEnumerable<object[]> ScenarioCases()
        {
            int i = 0;
            foreach (JsonElement sc in TestData.Scenarios.EnumerateArray())
            {
                yield return new object[] { i, sc.GetProperty("name").GetString() };
                i++;
            }
        }

        [Theory]
        [MemberData(nameof(ScenarioCases))]
        public void Scenario(int index, string name)
        {
            JsonElement sc = TestData.Scenarios[index];
            Assert.Equal(name, sc.GetProperty("name").GetString());
            GameState st = GameState.FromSnapshot(
                sc.GetProperty("board").GetString(),
                sc.GetProperty("colors").GetInt32(),
                sc.GetProperty("seed").GetUInt64(),
                sc.GetProperty("movesLeft").GetInt32(),
                TestData.Goals(sc.GetProperty("goals")));
            TestData.Same(name + ": board round trip", sc.GetProperty("board").GetString(), st.Snapshot());
            JsonElement mv = sc.GetProperty("move");
            Assert.True(st.IsValidMove(mv[0].GetInt32(), mv[1].GetInt32()), name + ": move should be valid");
            MoveResult res = st.ApplyMove(mv[0].GetInt32(), mv[1].GetInt32());
            JsonElement exp = sc.GetProperty("expect");
            TestData.Same(name + ": board after the move", exp.GetProperty("board").GetString(), st.Snapshot());
            TestData.Same(name + ": move result [waves, tiles, obstacle hits, created, triggered]",
                TestData.Ints(exp.GetProperty("result")), res.ToArray());
            TestData.Same(name + ": counters", TestData.Ints(exp.GetProperty("counters")), st.Counters());
        }

        public static IEnumerable<object[]> ReplayCases()
        {
            int i = 0;
            foreach (JsonElement g in TestData.Replays.EnumerateArray())
            {
                string label = g.GetProperty("level").GetProperty("id").GetString() + " seed " + g.GetProperty("seed").GetUInt64();
                yield return new object[] { i, label };
                i++;
            }
        }

        [Theory]
        [MemberData(nameof(ReplayCases))]
        public void Replay(int index, string label)
        {
            JsonElement g = TestData.Replays[index];
            LevelData level = TestData.LevelFromJson(g.GetProperty("level").GetRawText());
            GameState st = GameState.FromLevel(level, g.GetProperty("seed").GetUInt64());
            TestData.Same(label + ": starting board", g.GetProperty("start").GetString(), st.Snapshot());
            int[] targets = TestData.Ints(g.GetProperty("targets"));
            Assert.Equal(targets.Length, st.Goals.Length);
            for (int k = 0; k < targets.Length; k++) Assert.Equal(targets[k], st.Goals[k].Target);
            TestData.Same(label + ": starting counters", TestData.Ints(g.GetProperty("startCounters")), st.Counters());
            int step = 0;
            foreach (JsonElement s in g.GetProperty("steps").EnumerateArray())
            {
                string where = label + ", move " + (step + 1);
                Assert.True(s.GetProperty("validMoves").GetInt32() == st.GetValidMoves().Count, where + ": number of valid moves");
                JsonElement mv = s.GetProperty("move");
                MoveResult res = st.ApplyMove(mv[0].GetInt32(), mv[1].GetInt32());
                TestData.Same(where + ": board", s.GetProperty("board").GetString(), st.Snapshot());
                TestData.Same(where + ": move result", TestData.Ints(s.GetProperty("result")), res.ToArray());
                TestData.Same(where + ": counters", TestData.Ints(s.GetProperty("counters")), st.Counters());
                step++;
            }
            Assert.NotEqual(GameStatus.Playing, st.Status);
        }

        public static IEnumerable<object[]> AgentCases()
        {
            int i = 0;
            foreach (JsonElement g in TestData.AgentGames.EnumerateArray())
            {
                string label = g.GetProperty("level").GetString() + " " + g.GetProperty("agent").GetString() + " run " + g.GetProperty("run").GetInt32();
                yield return new object[] { i, label };
                i++;
            }
        }

        [Theory]
        [MemberData(nameof(AgentCases))]
        public void AgentGame(int index, string label)
        {
            JsonElement g = TestData.AgentGames[index];
            LevelData level = TestData.LevelById(g.GetProperty("level").GetString());
            string spec = g.GetProperty("agent").GetString();
            int run = g.GetProperty("run").GetInt32();
            ulong gameSeed = ulong.Parse(g.GetProperty("gameSeed").GetString(), CultureInfo.InvariantCulture);
            ulong agentSeed = ulong.Parse(g.GetProperty("agentSeed").GetString(), CultureInfo.InvariantCulture);
            Assert.Equal(gameSeed, Seeds.Derive(Seeds.Fnv1a64(level.id), run));
            Assert.Equal(agentSeed, Seeds.Derive(Seeds.Fnv1a64(level.id + "/" + spec), run));

            GameState st = GameState.FromLevel(level, gameSeed);
            IAgent agent = AgentFactory.Create(spec, agentSeed);
            int k = 0;
            foreach (JsonElement mv in g.GetProperty("moves").EnumerateArray())
            {
                Move m = agent.ChooseMove(st);
                TestData.Same(label + ", move " + (k + 1) + ": chosen move",
                    mv[0].GetInt32() + "," + mv[1].GetInt32(), m.A + "," + m.B);
                st.ApplyMove(m);
                k++;
            }
            Assert.NotEqual(GameStatus.Playing, st.Status);
            TestData.Same(label + ": final board", g.GetProperty("final").GetString(), st.Snapshot());
            TestData.Same(label + ": final counters", TestData.Ints(g.GetProperty("counters")), st.Counters());
        }
    }
}
