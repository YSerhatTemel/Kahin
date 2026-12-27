using System;

namespace Kahin.Core
{
    /// <summary>
    /// The contents of a level file (docs/RULES.md §3). Fields are public and lower-case on
    /// purpose: Unity's JsonUtility and System.Text.Json (with IncludeFields) both read the
    /// same JSON into this class without extra attributes.
    /// </summary>
    [Serializable]
    public class LevelData
    {
        public string id = "";
        public string name = "";
        public int width;
        public int height;
        public int colors;
        public int moves;
        public string[] grid = new string[0];
        public GoalData[] goals = new GoalData[0];

        public void Validate()
        {
            if (width < 3 || width > 10 || height < 3 || height > 10)
                throw new ArgumentException(id + ": board size must be 3..10");
            if (colors < 3 || colors > 6)
                throw new ArgumentException(id + ": colors must be 3..6");
            if (moves < 1)
                throw new ArgumentException(id + ": moves must be >= 1");
            if (grid == null || grid.Length != height)
                throw new ArgumentException(id + ": grid does not match width/height");
            foreach (string row in grid)
            {
                if (row == null || row.Length != width)
                    throw new ArgumentException(id + ": grid does not match width/height");
                foreach (char ch in row)
                {
                    if (".#BSID".IndexOf(ch) < 0)
                        throw new ArgumentException(id + ": bad grid character '" + ch + "'");
                }
            }
            if (goals == null || goals.Length == 0)
                throw new ArgumentException(id + ": at least one goal is needed");
            foreach (GoalData g in goals)
            {
                GoalType type = Goal.ParseType(g.type);
                if (type == GoalType.Color && (g.color < 0 || g.color >= colors || g.count <= 0))
                    throw new ArgumentException(id + ": color goal needs a valid color and a count");
            }
        }
    }

    /// <summary>A goal as written in a level file; count 0 means "all on the starting board".</summary>
    [Serializable]
    public class GoalData
    {
        public string type = "";
        public int color = -1;
        public int count;

        public GoalData()
        {
        }

        public GoalData(string type, int color, int count)
        {
            this.type = type;
            this.color = color;
            this.count = count;
        }
    }
}
