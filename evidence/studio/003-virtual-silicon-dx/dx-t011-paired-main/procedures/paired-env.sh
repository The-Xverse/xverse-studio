# Reuse the admitted DX qualification environment with the assembled inputs.
source "$VSDX_ROOT/dx-test-env.sh"
export STUDIO_DX_WT="$VSDX_ROOT/worktrees/studio-main-dx"
export PLATFORM_DX_WT="$VSDX_ROOT/worktrees/platform-dx-main-verify"
export DX_HDK="$PLATFORM_DX_WT/build/paired-dx-hdk/m55-apb3-reference-hdk-1.1.0"
export DX_HDK_TRUST="$DX_HDK.trust-candidate.json"
export DX_PLATFORM_CONTRACTS="$PLATFORM_DX_WT/specs/025-virtual-silicon-dx/contracts"
export DX_SAMPLE_WORKSPACE="$PLATFORM_DX_WT/examples/rtl-cosim/virtual-hdk/m55-apb3/sample-workspace"
export DX_VSCODE_PROFILE="$VSDX_ROOT/scratch/dx-t011-paired-main/vscode"
