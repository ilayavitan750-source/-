"""vc_worker.py — voice conversion with Chatterbox VC (MIT, Resemble AI). Runs in its own Python that has
`chatterbox-tts` installed (it needs PyTorch, so it is optional and kept out of the main install).

Usage: vc_worker.py jobs.json      jobs: [{"in": wav, "ref": wav, "out": wav}, …]
Prints "P <fraction>" lines. Skips jobs whose output already exists, so an interrupted run resumes.
"""
import json, os, sys


def main():
    jobs = json.load(open(sys.argv[1], encoding='utf-8'))
    todo = [j for j in jobs if not os.path.exists(j['out'])]
    if not todo:
        print('P 1.0', flush=True); return
    import torch, torchaudio as ta
    torch.set_num_threads(os.cpu_count() or 4)
    from chatterbox.vc import ChatterboxVC
    dev = 'cuda' if torch.cuda.is_available() else 'cpu'
    m = ChatterboxVC.from_pretrained(dev)
    cur_ref = None
    for k, j in enumerate(todo):
        if j['ref'] != cur_ref:                         # speaker embedding is computed once per reference
            m.set_target_voice(j['ref']); cur_ref = j['ref']
        w = m.generate(j['in'])
        ta.save(j['out'] + '.part.wav', w, m.sr); os.replace(j['out'] + '.part.wav', j['out'])
        print('P', round((len(jobs) - len(todo) + k + 1) / len(jobs), 4), flush=True)


if __name__ == '__main__':
    main()
