/** Compatibility export; supply navigation is registered in navigation/pages/supply. */
import {workspaceDefinitions} from './workspaces';
export const supplyGroups=workspaceDefinitions.find(space=>space.id==='supply')!.groups;
