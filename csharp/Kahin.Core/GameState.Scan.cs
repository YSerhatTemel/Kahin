using System.Collections.Generic;

namespace Kahin.Core
{
    // Whole-board scans (valid moves, runs of three). Agents spend most of their time here, so
    // these compare a whole row of cells at once instead of one pair at a time. ValidPair and
    // LineAt in GameState.cs are the plain form of the same rules (docs/RULES.md §5); the tests
    // check that both agree.
    public sealed partial class GameState
    {
        // A row is packed into one 64-bit number, 6 bits per cell; bit c of a cell is set when its
        // match color is c. Shifting a row by 6 bits moves it by one cell, and "&" between two rows
        // keeps the cells where both have the same color.
        const int CellBits = 6;
        const int MaxPackedSize = 10; // 10 cells * 6 bits = 60 bits: the largest board of docs/RULES.md §1
        const ulong CellOnes = 0x0041041041041041UL; // the lowest bit of each of the 10 cells

        /// <summary>False only for boards outside docs/RULES.md §1; those are scanned pair by pair.</summary>
        bool CanPack
        {
            get { return Width <= MaxPackedSize && Height <= MaxPackedSize && NumColors <= MaxColors; }
        }

        /// <summary>Packs Colors and Specials. Board row y is ColorRows[y + 2]; the rows around the board stay 0.</summary>
        void PackRows(Work k)
        {
            int[] colors = Colors;
            SpecialKind[] specials = Specials;
            int rowBits = Width * CellBits;
            int i = 0;
            for (int y = 0; y < Height; y++)
            {
                ulong colorRow = 0;
                ulong specialRow = 0;
                for (int shift = 0; shift < rowBits; shift += CellBits)
                {
                    int c = colors[i];
                    if (c >= 0) colorRow |= 1UL << (shift + c);
                    if (specials[i] != SpecialKind.None) specialRow |= 1UL << shift;
                    i++;
                }
                k.ColorRows[y + 2] = colorRow;
                k.SpecialRows[y] = specialRow;
            }
        }

        /// <summary>The lowest bit of every cell that has any bit set.</summary>
        static ulong CellsWithAny(ulong row)
        {
            row |= row >> 3;
            return (row | row >> 1 | row >> 2) & CellOnes;
        }

        /// <summary>For every cell, the colors that two of its neighbours in the row already line up.</summary>
        static ulong LineInRow(ulong row)
        {
            ulong left = row << CellBits;
            ulong right = row >> CellBits;
            return (left & row << 2 * CellBits) | (right & row >> 2 * CellBits) | (left & right);
        }

        /// <summary>
        /// Adds the valid moves to output in the order of docs/RULES.md §5 and tells whether there
        /// is one. With output null it stops at the first. Needs PackRows first.
        /// </summary>
        bool ScanMoves(Work k, List<Move> output)
        {
            ulong[] rows = k.ColorRows;
            int w = Width;
            bool found = false;
            ulong here = rows[2];
            ulong hereLine = LineInRow(here);
            ulong hereCells = CellsWithAny(here);
            for (int y = 0; y < Height; y++)
            {
                ulong up = rows[y + 1];
                ulong below = rows[y + 3];
                ulong below2 = rows[y + 4];
                ulong belowLine = LineInRow(below);
                ulong belowCells = CellsWithAny(below);
                ulong hereFull = (hereCells << CellBits) - hereCells; // all 6 bits of every cell with a color
                ulong belowFull = (belowCells << CellBits) - belowCells;

                // Swap with the right neighbour: each tile needs a line in its new cell, without
                // the cell it came from. Two tiles of the same color (here & right) do not count.
                ulong right = here >> CellBits;
                ulong upLine = up & rows[y];
                ulong inColumn = upLine | (below & below2) | (up & below);
                ulong intoHere = ((here << CellBits & here << 2 * CellBits) | inColumn) & hereFull;
                ulong intoRight = (((right & here >> 2 * CellBits) | inColumn) & hereFull) >> CellBits;
                ulong across = CellsWithAny((right & ~here & intoHere) | (here & ~right & intoRight));

                // Swap with the neighbour below.
                intoHere = (hereLine | upLine) & hereFull;
                ulong intoBelow = (belowLine | (below2 & rows[y + 5])) & belowFull;
                ulong down = CellsWithAny((below & ~here & intoHere) | (here & ~below & intoBelow));

                // A special tile can be swapped with any tile.
                ulong special = k.SpecialRows[y];
                ulong specialBelow = k.SpecialRows[y + 1];
                if ((special | specialBelow) != 0)
                {
                    ulong tiles = hereCells | special; // color bombs have no color
                    across |= (special | special >> CellBits) & tiles & tiles >> CellBits;
                    down |= (special | specialBelow) & tiles & (belowCells | specialBelow);
                }

                if ((across | down) != 0)
                {
                    if (output == null) return true;
                    found = true;
                    for (int i = y * w; (across | down) != 0; i++)
                    {
                        if ((across & 1) != 0) output.Add(new Move(i, i + 1));
                        if ((down & 1) != 0) output.Add(new Move(i, i + w));
                        across >>= CellBits;
                        down >>= CellBits;
                    }
                }
                here = below;
                hereLine = belowLine;
                hereCells = belowCells;
            }
            return found;
        }

        /// <summary>
        /// Which rows (bit y) and columns (any bit of cell x) hold a run of three or more.
        /// False when there is none. Needs PackRows first.
        /// </summary>
        bool ScanRuns(Work k, out int rowsWithRun, out ulong columnsWithRun)
        {
            ulong[] rows = k.ColorRows;
            rowsWithRun = 0;
            columnsWithRun = 0;
            for (int y = 0; y < Height; y++)
            {
                ulong row = rows[y + 2];
                if ((row & row >> CellBits & row >> 2 * CellBits) != 0) rowsWithRun |= 1 << y;
                columnsWithRun |= row & rows[y + 3] & rows[y + 4];
            }
            return rowsWithRun != 0 || columnsWithRun != 0;
        }
    }
}
