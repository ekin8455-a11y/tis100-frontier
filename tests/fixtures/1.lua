function get_layout_ext()
    return {{TILE_COMPUTE}}
end

function get_streams()
    local values = {42, -7, 0}
    return {
        {STREAM_INPUT, "IN", 0, values},
        {STREAM_OUTPUT, "OUT", 0, values},
    }
end
