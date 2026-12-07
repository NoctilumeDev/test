# Finite IR optimizer experiment

The candidate reads `--input` IR JSON and writes `--output` IR JSON. The observer
owns the input domain, independent interpreter, restricted C emitter, GCC calls,
native execution and comparison. Candidate output is an IR, not an accepted
verdict.

For `x` from 0 to 255 and `k` in `{1,2,127,128,255}`, `add8(x,k)` is addition
modulo 256. The broken optimizer folds `add8(x,k)>x` to true and changes 513 of
1280 outputs. The repair transforms it to `x<256-k`, preserving all tested
outputs while still removing the modular addition. Performance is not measured.

The contract is [compiler-v1.json](../../contracts/compiler-v1.json). Missing
tools, a failed baseline oracle, incomplete output or changed execution artifacts
cannot establish successful semantics. The installed GCC toolchain is trusted;
binding the driver does not independently qualify cc1, assembler, linker,
headers or runtime. This is not a complete compiler or a proof over all IR.
