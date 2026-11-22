# WRL Component Explorer — Scene Engine Specification

## Purpose
Reconstruct the Cortona3D ObjectVM component hierarchy as a
Three.js scene while preserving component identity, transforms,
shared geometry and visibility.

## Authoritative inputs
- exports/component_hierarchy.json
- exports/geometry_catalogue.json
- exports/geometries/*.obj

The hierarchy is authoritative for parent-child relationships,
instance transforms and visibility.

## Scene structure
- Create one THREE.Group for each ObjectVM component.
- Nest child component groups under their actual parent groups.
- Preserve each component DEF and name as metadata.
- Keep geometry resources separate from component instances.
- Parse each unique shared OBJ geometry once.
- Reuse geometry across instances without merging component identity.

## Transform requirements
- Apply translation, axis-angle rotation and scale locally.
- Inherit parent transformations through the Three.js group tree.
- Preserve center and scaleOrientation metadata.
- Implement complete VRML Transform composition:
  T * C * R * SO * S * inverse(SO) * inverse(C).

## Visibility requirements
- which_choice = -1 means no selected Switch child.
- which_choice = 0 selects the ObjectVM Transform child.
- Material transparency is independent of Switch visibility.
- VRML transparency 0 means opaque.
- VRML transparency 1 means fully transparent.
- Intermediate transparency must be preserved.
- A hidden parent must hide its descendants.

## Geometry requirements
- Shared geometry is loaded once per geometry ID.
- Each component instance retains its own Object3D and material.
- Never merge components solely because they share a geometry ID.
- Missing or unsupported geometry must be reported, not silently omitted.

## Initial scope
The current catalogue contains four shared IndexedFaceSet meshes
and 48 component instances. This is a partial scene, not the
complete 69-component WRL model.

The inline Oil Sump Pan exporter remains a separate verified
workflow until generic inline geometry export is implemented.

## Validation
- Preserve all 69 hierarchy components.
- Verify all parent-child relationships.
- Verify all shared geometry references resolve.
- Compare local transforms and visibility with source metadata.
- Confirm shared geometry is reused without losing instance identity.
- Keep the verified Oil Sump Pan extraction workflow operational.

## Development boundaries
This specification and scene-engine implementation belong to
the dev/scene-engine branch.
Do not modify the other development worktrees.
Do not alter the verified main branch.
