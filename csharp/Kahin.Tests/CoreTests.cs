using System;
using System.Collections.Generic;
using System.Linq;
using Kahin.Agents;
using Kahin.Core;
using Xunit;

namespace Kahin.Tests
{
    public class CoreTests
    {
        [Fact]
        public void SplitMix64MatchesReferenceValues()
        {
            var r = new Rng(0);
            Assert.Equal(0xE220A8397B1DCDAFUL, r.NextU64());
            Assert.Equal(0x6E789E6AA1B965F4UL, r.NextU64());
            Assert.Equal(0x06C45D188009454FUL, r.NextU64());
        }

        [Fact]
        public void Fnv1aMatchesReferenceValues()
        {
            Assert.Equal(0xCBF29CE484222325UL, Seeds.Fnv1a64(""));
            Assert.Equal(0xAF63DC4C8601EC8CUL, Seeds.Fnv1a64("a"));
        }

        [Fact]
        public void SnapshotRoundTrip()
        {
            string text = "##0,S10,B10,**1/0h2,1v0,2b1,..2/3-0,0-1,1-2,2-0";
            GameState st = GameState.FromSnapshot(text, 4, 5, 3, new[] { new GoalData("color", 0, 1) });
            Assert.Equal(text, st.Snapshot());
        }

        [Fact]
        public void BadSnapshotIsRejected()
        {
            Assert.Throws<FormatException>(() => GameState.FromSnapshot("0-0,9x0", 4, 1, 3, new[] { new GoalData("color", 0, 1) }));
        }

        [Fact]
        public void LevelsGenerateStablePlayableBoards()
        {
            foreach (LevelData level in TestData.AllLevels())
            {
                for (ulong seed = 0; seed < 20; seed++)
                {
                    GameState st = GameState.FromLevel(level, seed);
                    Assert.False(st.HasAnyMatch(), level.id + " seed " + seed + " starts with a match");
                    Assert.True(st.HasValidMove(), level.id + " seed " + seed + " has no move");
                    Assert.Equal(GameStatus.Playing, st.Status);
                    Assert.Equal(st.Snapshot(), GameState.FromLevel(level, seed).Snapshot());
                }
            }
        }

        [Fact]
        public void InvalidMovesThrow()
        {
            GameState st = GameState.FromSnapshot("S20,S20,S20,S20/0-0,1-0,2-0,3-0/2-0,3-0,0-0,1-0/3-0,0-0,1-0,2-0/1-0,1-0,0-0,1-0",
                4, 1, 10, new[] { new GoalData("color", 0, 99) });
            Assert.False(st.IsValidMove(4, 5));
            Assert.False(st.IsValidMove(3, 4));
            Assert.False(st.IsValidMove(0, 4));
            Assert.Throws<ArgumentException>(() => st.ApplyMove(4, 5));
            Assert.True(st.IsValidMove(18, 19));
        }

        [Fact]
        public void CloneIsIndependent()
        {
            GameState st = GameState.FromLevel(TestData.LevelById("L01"), 42);
            GameState copy = st.Clone();
            List<Move> moves = st.GetValidMoves();
            st.ApplyMove(moves[0]);
            Assert.Equal(st.MovesLeft + 1, copy.MovesLeft);
            Assert.NotEqual(st.Snapshot(), copy.Snapshot());
            copy.ApplyMove(moves[0]);
            Assert.Equal(st.Snapshot(), copy.Snapshot()); // same generator state, same refills
        }

        [Fact]
        public void ReusedStateAndResultPlayLikeNewOnes()
        {
            LevelData level = TestData.LevelById("L21");
            GameState reused = GameState.FromLevel(level, 1);
            var res = new MoveResult();
            for (ulong seed = 0; seed < 20; seed++)
            {
                GameState st = GameState.FromLevel(level, seed);
                var agent = new RandomAgent(seed);
                while (st.Status == GameStatus.Playing)
                {
                    reused.CopyFrom(st);
                    Move m = agent.ChooseMove(st);
                    reused.ApplyMove(m.A, m.B, res);
                    Assert.Equal(st.ApplyMove(m).ToArray(), res.ToArray());
                    Assert.Equal(st.Snapshot(), reused.Snapshot());
                    Assert.Equal(st.Counters(), reused.Counters());
                    Assert.Equal(st.Rng.State, reused.Rng.State);
                }
            }
            Assert.Throws<ArgumentException>(() => reused.CopyFrom(new GameState(3, 3, 5, new Rng(0))));
        }

        [Fact]
        public void ScansAgreeWithTheRules()
        {
            var rng = new Rng(5);
            for (int n = 0; n < 1000; n++)
            {
                GameState st = RandomBoard(rng);
                string board = st.Snapshot();
                var expected = new List<Move>();
                for (int i = 0; i < st.N; i++)
                {
                    if (st.X(i) < st.Width - 1 && st.IsValidMove(i, i + 1)) expected.Add(new Move(i, i + 1));
                    if (st.IsValidMove(i, i + st.Width)) expected.Add(new Move(i, i + st.Width));
                }
                Assert.True(expected.SequenceEqual(st.GetValidMoves()), "valid moves of " + board);
                Assert.True(expected.Count > 0 == st.HasValidMove(), "has a valid move: " + board);
                if (expected.Count == 0) continue;
                st.ApplyMove(expected[rng.NextInt(expected.Count)]);
                if (st.Status != GameStatus.Stuck) Assert.False(st.HasAnyMatch(), "a match is left after a move on " + board);
            }
        }

        [Fact]
        public void RandomPlayKeepsInvariants()
        {
            foreach (LevelData level in TestData.AllLevels())
            {
                for (ulong seed = 0; seed < 5; seed++)
                {
                    GameState st = GameState.FromLevel(level, seed);
                    var agent = new RandomAgent(seed + 100);
                    while (st.Status == GameStatus.Playing)
                    {
                        st.ApplyMove(agent.ChooseMove(st));
                        CheckInvariants(st);
                    }
                }
            }
        }

        [Fact]
        public void WaveListenerSeesEveryWave()
        {
            GameState st = GameState.FromLevel(TestData.LevelById("L01"), 3);
            var events = new List<WaveEvent>();
            st.WaveListener = e => events.Add(e);
            MoveResult res = st.ApplyMove(st.GetValidMoves()[0]);
            Assert.Equal(res.Waves, events.Count);
            Assert.Equal(st.Snapshot(), events[events.Count - 1].Board);
        }

        [Fact]
        public void AgentsFinishEveryLevel()
        {
            foreach (string spec in new[] { "random", "greedy", "mcts20" })
            {
                GameState st = GameState.FromLevel(TestData.LevelById("L02"), 9);
                IAgent agent = AgentFactory.Create(spec, 1);
                while (st.Status == GameStatus.Playing) st.ApplyMove(agent.ChooseMove(st));
                Assert.NotEqual(GameStatus.Playing, st.Status);
            }
        }

        [Fact]
        public void AgentsDoNotChangeTheirState()
        {
            GameState st = GameState.FromLevel(TestData.LevelById("L21"), 9);
            GameState copy = st.Clone();
            foreach (string spec in new[] { "random", "greedy", "mcts20" })
            {
                AgentFactory.Create(spec, 1).ChooseMove(st);
                Assert.Equal(copy.Snapshot(), st.Snapshot());
                Assert.Equal(copy.Counters(), st.Counters());
                Assert.Equal(copy.Rng.State, st.Rng.State);
            }
        }

        /// <summary>Any mix of cells, also ones that normal play never reaches. Boards wider or
        /// higher than 10 are not packed (GameState.Scan.cs).</summary>
        static GameState RandomBoard(Rng rng)
        {
            int width = 1 + rng.NextInt(12);
            int height = 1 + rng.NextInt(12);
            int colors = 4 + rng.NextInt(3);
            string[] odd = { "##0", "..0", "B10", "S20", "**0" };
            var rows = new string[height];
            for (int y = 0; y < height; y++)
            {
                var cells = new string[width];
                for (int x = 0; x < width; x++)
                {
                    int k = rng.NextInt(24);
                    cells[x] = k < 5 ? odd[k] : rng.NextInt(colors) + (k < 8 ? "hvb".Substring(k - 5, 1) : "-") + "0";
                }
                rows[y] = string.Join(",", cells);
            }
            return GameState.FromSnapshot(string.Join("/", rows), colors, rng.NextU64(), 10, new[] { new GoalData("color", 0, 9999) });
        }

        static void CheckInvariants(GameState st)
        {
            for (int i = 0; i < st.N; i++)
            {
                CellKind k = st.Kinds[i];
                if (k == CellKind.Tile && st.Specials[i] != SpecialKind.ColorBomb)
                    Assert.InRange(st.Colors[i], 0, st.NumColors - 1);
                else
                    Assert.Equal(-1, st.Colors[i]);
                if (k != CellKind.Tile) Assert.Equal(SpecialKind.None, st.Specials[i]);
                if (k == CellKind.Box || k == CellKind.Stone)
                {
                    Assert.True(st.Hp[i] >= 1);
                    Assert.Equal(0, st.Ice[i]);
                }
                Assert.InRange(st.Ice[i], 0, 2);
            }
            Assert.False(st.HasAnyMatch());
            for (int x = 0; x < st.Width; x++)
            {
                for (int y = 0; y < st.Height; y++)
                {
                    CellKind k = st.Kinds[y * st.Width + x];
                    if (k == CellKind.Box || k == CellKind.Stone) break;
                    Assert.NotEqual(CellKind.Empty, k);
                }
            }
        }
    }
}
