using System;

namespace Kahin.Core
{
    public enum CellKind
    {
        Void = 0,
        Empty = 1,
        Tile = 2,
        Box = 3,
        Stone = 4
    }

    public enum SpecialKind
    {
        None = 0,
        RocketH = 1,
        RocketV = 2,
        Bomb = 3,
        ColorBomb = 4
    }

    /// <summary>Numeric values are part of the golden files; do not reorder.</summary>
    public enum GameStatus
    {
        Playing = 0,
        Won = 1,
        Lost = 2,
        Stuck = 3
    }

    public enum GoalType
    {
        Color,
        Box,
        Stone,
        Ice
    }

    /// <summary>A swap of two orthogonally adjacent cells, always stored with A &lt; B.</summary>
    public readonly struct Move : IEquatable<Move>
    {
        public readonly int A;
        public readonly int B;

        public Move(int a, int b)
        {
            if (a <= b)
            {
                A = a;
                B = b;
            }
            else
            {
                A = b;
                B = a;
            }
        }

        public bool Equals(Move other)
        {
            return A == other.A && B == other.B;
        }

        public override bool Equals(object obj)
        {
            return obj is Move other && Equals(other);
        }

        public override int GetHashCode()
        {
            return A * 4099 + B;
        }

        public override string ToString()
        {
            return "(" + A + ", " + B + ")";
        }

        public static bool operator ==(Move left, Move right)
        {
            return left.Equals(right);
        }

        public static bool operator !=(Move left, Move right)
        {
            return !left.Equals(right);
        }
    }

    /// <summary>A goal with its resolved target count.</summary>
    public readonly struct Goal
    {
        public readonly GoalType Type;
        public readonly int Color;
        public readonly int Target;

        public Goal(GoalType type, int color, int target)
        {
            Type = type;
            Color = color;
            Target = target;
        }

        public static GoalType ParseType(string name)
        {
            switch (name)
            {
                case "color": return GoalType.Color;
                case "box": return GoalType.Box;
                case "stone": return GoalType.Stone;
                case "ice": return GoalType.Ice;
                default: throw new ArgumentException("unknown goal type '" + name + "'");
            }
        }
    }

    /// <summary>What one move did, summed over all of its waves.</summary>
    public sealed class MoveResult
    {
        public int Waves;
        public int TilesCleared;
        public int ObstacleHits;
        public int SpecialsCreated;
        public int SpecialsTriggered;

        public void Clear()
        {
            Waves = 0;
            TilesCleared = 0;
            ObstacleHits = 0;
            SpecialsCreated = 0;
            SpecialsTriggered = 0;
        }

        /// <summary>Same order as MoveResult.to_list() in Python.</summary>
        public int[] ToArray()
        {
            return new[] { Waves, TilesCleared, ObstacleHits, SpecialsCreated, SpecialsTriggered };
        }
    }

    /// <summary>
    /// Sent to GameState.WaveListener after every wave, for animation and debugging.
    /// Hits are the cells hit in the wave (index order); Created lists the cells where a
    /// special appeared; Board is the snapshot after gravity and refill.
    /// </summary>
    public sealed class WaveEvent
    {
        public int Index;
        public int[] Hits;
        public int[] Created;
        public string Board;
    }
}
