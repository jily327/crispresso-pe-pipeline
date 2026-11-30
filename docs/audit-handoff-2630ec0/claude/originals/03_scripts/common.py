"""Shared synthetic fixtures for the audit experiments (invented sequences)."""
import random
from peanalyzer.fastq import FastqRecord
from peanalyzer.schemas import Target, reverse_complement

rng = random.Random(7)


def rand(n):
    return ''.join(rng.choice('ACGT') for _ in range(n))


def record(name, seq, mate, qual='I'):
    return FastqRecord(f'@{name}/{mate}\n'.encode(), (seq + '\n').encode(), b'+\n',
                       ((qual * len(seq)) + '\n').encode())


def pair(name, molecule, left_len, right_len, qual='I'):
    """Inward-facing prepared mates: R1 = molecule[:L], R2 = rc(molecule[-R:])."""
    return (record(name, molecule[:left_len], 1, qual),
            record(name, reverse_complement(molecule[-right_len:]), 2, qual))


def make_target(wt, pe, spacer, extension, copy='A'):
    return Target(target_name='T1', copy_name=copy, wt_sequence=wt, prime_edited_sequence=pe,
                  pegRNA_spacer=spacer, pegRNA_extension=extension)


def substitution_target(length=180, edit_at=90, copy='A', wt=None):
    """Three intended substitutions; spacer on the forward strand upstream."""
    wt = wt or rand(length)
    pe = list(wt)
    for offset in (0, 2, 4):
        p = edit_at + offset
        pe[p] = {'A': 'C', 'C': 'G', 'G': 'T', 'T': 'A'}[wt[p]]
    pe = ''.join(pe)
    spacer = wt[edit_at - 25:edit_at - 5]
    extension = reverse_complement(pe[edit_at - 15:edit_at + 15])
    return make_target(wt, pe, spacer, extension, copy), wt, pe
