-- The Ramp: a 21 m concrete ramp that curls to 170 degrees. The models are streamed by this
-- resource and every client places its own copy (with collision) while it is near, on the ground at Config.Ramp

-- Do not load anything here if the ramp is disabled
if not Config.Ramp or not Config.Ramp.enabled then
    return
end

Utils = Utils or exports['lc_utils']:GetUtils()

local MODELS = {
    ramp = "lc_thrusters_ramp",
    marks = "lc_thrusters_ramp_marks",
}

local placement = {
    coords = Config.Ramp.coords,
    heading = Config.Ramp.heading,
}
local spawned = {}
local blip = nil
local busy = false              -- A spawn is loading models, the loop and the command wait for it
local failed = false            -- The models are missing: stop retrying (and printing) until the ramp is placed again
local speedLimit = nil          -- km/h set with the speed limit command, nil when off
local limitedVehicle = nil      -- Vehicle the speed limit is applied to

-----------------------------------------------------------------------------------------------------------------------------------------
-- Functions
-----------------------------------------------------------------------------------------------------------------------------------------

local function loadModel(model)
    local hash = GetHashKey(model)
    if not IsModelInCdimage(hash) then
        print(("^3[lc_thrusters] Ramp model not found: ^1%s^3. Check that the .ydr and .ytyp files are in 'stream' and the 'data_file' line is in fxmanifest.lua^7"):format(model))
        return nil
    end
    RequestModel(hash)
    local timeout = GetGameTimer() + 10000
    while not HasModelLoaded(hash) and GetGameTimer() < timeout do
        Wait(10)
    end
    if not HasModelLoaded(hash) then
        print(("^3[lc_thrusters] Ramp model took too long to load: ^1%s^7"):format(model))
        return nil
    end
    return hash
end

local function findGroundZ(coords)
    -- The map's collision may still be streaming in when the player arrives, so it asks for it and tries for a few seconds
    local timeout = GetGameTimer() + 5000
    while GetGameTimer() < timeout do
        RequestCollisionAtCoord(coords.x, coords.y, coords.z)
        local found, groundZ = GetGroundZFor_3dCoord(coords.x, coords.y, coords.z + 50.0, false)
        if found then
            return groundZ
        end
        Wait(100)
    end
    return coords.z
end

local function createFixedObject(hash, position, heading)
    local object = CreateObjectNoOffset(hash, position.x, position.y, position.z, false, false, false)
    if not DoesEntityExist(object) then
        SetModelAsNoLongerNeeded(hash)
        return nil
    end
    SetEntityHeading(object, heading)
    FreezeEntityPosition(object, true)
    SetEntityLodDist(object, 1000)
    SetModelAsNoLongerNeeded(hash)
    return object
end

local function spawnRamp()
    busy = true
    local rampHash = loadModel(MODELS.ramp)
    if not rampHash then
        failed = true
        busy = false
        return
    end

    local coords = placement.coords
    local groundZ = findGroundZ(coords)

    spawned.ramp = createFixedObject(rampHash, vector3(coords.x, coords.y, groundZ - Config.Ramp.sink), placement.heading)

    if Config.Ramp.markings then
        local marksHash = loadModel(MODELS.marks)
        if marksHash then
            spawned.marks = createFixedObject(marksHash, vector3(coords.x, coords.y, groundZ), placement.heading)
        end
    end
    busy = false
end

local function clearRamp()
    for key, object in pairs(spawned) do
        if DoesEntityExist(object) then
            DeleteObject(object)
        end
        spawned[key] = nil
    end
end

local function createRampBlip()
    if blip and DoesBlipExist(blip) then
        RemoveBlip(blip)
    end
    local blipConfig = Config.Ramp.blip
    blip = Utils.Blips.createBlipForCoords(placement.coords.x, placement.coords.y, placement.coords.z, blipConfig.sprite, blipConfig.color,
        blipConfig.name, blipConfig.scale, false)
end

local function isOnSurface(vehicle)
    -- A compressed suspension means that wheel presses on something, whatever the car's angle. IsEntityInAir looks for ground below
    -- the car, so on the vertical wall it reported the car as flying
    for wheel = 0, GetVehicleNumberOfWheels(vehicle) - 1 do
        if GetVehicleWheelSuspensionCompression(vehicle, wheel) > 0.0 then
            return true
        end
    end
    return false
end

local function releaseSpeedLimit()
    if limitedVehicle and DoesEntityExist(limitedVehicle) then
        SetVehicleMaxSpeed(limitedVehicle, 0.0)
    end
    limitedVehicle = nil
end

-----------------------------------------------------------------------------------------------------------------------------------------
-- Threads
-----------------------------------------------------------------------------------------------------------------------------------------

Citizen.CreateThread(function()
    Wait(1000)
    Utils.loadLanguageFile(Lang)

    if Config.Ramp.blip.enabled then
        createRampBlip()
    end

    while true do
        if not busy and not failed then
            local distance = #(GetEntityCoords(PlayerPedId()) - placement.coords)
            if not spawned.ramp and distance < Config.Ramp.spawnDistance then
                spawnRamp()
            elseif spawned.ramp and distance > Config.Ramp.despawnDistance then
                clearRamp()
            end
        end
        Wait(1000)
    end
end)

-- Speed limit of the vehicle the player drives. It only holds while a wheel touches a surface (the wall and the upside-down track
-- included), so falls and thruster flight are never capped
if Config.Ramp.speedLimitCommand.enabled then
    CreateThread(function()
        while true do
            if speedLimit then
                local ped = PlayerPedId()
                local vehicle = GetVehiclePedIsIn(ped, false)
                if vehicle == 0 or GetPedInVehicleSeat(vehicle, -1) ~= ped then
                    vehicle = nil
                end
                if vehicle ~= limitedVehicle then
                    releaseSpeedLimit()
                    limitedVehicle = vehicle
                end
                if limitedVehicle then
                    local limit = speedLimit / 3.6
                    if isOnSurface(limitedVehicle) then
                        SetVehicleMaxSpeed(limitedVehicle, limit)
                        -- The game's limiter can be overrun on the wall (the fan and the thrusters push the car too), so the speed is
                        -- also brought back to the limit directly
                        local speed = GetEntitySpeed(limitedVehicle)
                        if speed > limit * 1.02 then
                            SetEntityVelocity(limitedVehicle, GetEntityVelocity(limitedVehicle) * (limit / speed))
                        end
                    else
                        SetVehicleMaxSpeed(limitedVehicle, 0.0)
                    end
                    Wait(0)
                else
                    Wait(100)
                end
            else
                Wait(500)
            end
        end
    end)
end

-----------------------------------------------------------------------------------------------------------------------------------------
-- Commands
-----------------------------------------------------------------------------------------------------------------------------------------

if Config.Ramp.placementCommand.enabled then
    RegisterCommand(Config.Ramp.placementCommand.name, function()
        local ped = PlayerPedId()
        local coords = GetEntityCoords(ped)
        local entity = IsPedInAnyVehicle(ped, false) and GetVehiclePedIsIn(ped, false) or ped

        while busy do
            Wait(100)
        end
        clearRamp()
        failed = false
        placement.coords = coords
        placement.heading = GetEntityHeading(entity)
        spawnRamp()
        if Config.Ramp.blip.enabled then
            createRampBlip()
        end

        print(("[lc_thrusters] Config.Ramp:\n    coords = vector3(%.2f, %.2f, %.2f),\n    heading = %.1f,"):format(coords.x, coords.y,
            coords.z, placement.heading))
        exports['lc_utils']:notify("success", Utils.translate('ramp_moved'))
    end, true)
end

if Config.Ramp.speedLimitCommand.enabled then
    RegisterCommand(Config.Ramp.speedLimitCommand.name, function(_, args)
        local kmh = tonumber(args[1] or "0")
        if not kmh then
            local name = Config.Ramp.speedLimitCommand.name
            exports['lc_utils']:notify("error", Utils.translate('ramp_speed_usage'):format(name, name))
            return
        end
        if kmh <= 0 then
            speedLimit = nil
            releaseSpeedLimit()
            exports['lc_utils']:notify("success", Utils.translate('ramp_speed_off'))
        else
            speedLimit = kmh
            exports['lc_utils']:notify("success", Utils.translate('ramp_speed_on'):format(math.floor(kmh + 0.5)))
        end
    end, false)
end

AddEventHandler('onResourceStop', function(resourceName)
    if resourceName ~= GetCurrentResourceName() then return end
    clearRamp()
    releaseSpeedLimit()
    if blip and DoesBlipExist(blip) then
        RemoveBlip(blip)
    end
end)
