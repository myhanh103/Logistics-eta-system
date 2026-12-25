local car = require('car')
local process_way = car.process_way

local function setup()
  local p = car.setup()
  p.vehicle_max_speed = 60
  p.vehicle_width = 0.8
  p.vehicle_length = 2.0
  p.vehicle_weight = 300
  p.service_penalties.alley = 1
  p.access_tag_whitelist['motorcycle'] = true
  p.access_tags_hierarchy = Sequence { 'motorcycle', 'motor_vehicle', 'vehicle', 'access' }
  p.restrictions = Sequence { 'motorcycle', 'motor_vehicle', 'vehicle' }
  return p
end

local function motorbike_way(profile, way, result, relations)
  local highway = way:get_value_by_key('highway')
  local tag = way:get_value_by_key('motorcycle')
  if (highway == 'motorway' or highway == 'motorway_link') and tag ~= 'yes' and tag ~= 'designated' then
    return
  end
  process_way(profile, way, result, relations)
end

return { setup = setup, process_way = motorbike_way, process_node = car.process_node, process_turn = car.process_turn }
