from enum import Enum

class ParkingAreaType(Enum):
    ON_STREET = 0
    OFF_STREET = 1

class VehicleState(Enum):
    IGNORE = 0
    INCOMING = 1
    ROUTING = 2
    CRUISING_TO_TARGET = 3
    CRUISING_FOR_PARKING = 4
    DRIVE_TO_GARAGE = 5
    PARKING_MANEUVER = 6
    PARKING = 7

class TimeStamps(Enum):
    START_OF_TRAVEL = 0
    START_OF_CRUISING = 1
    ABORT_CRUISING = 2
    END_OF_CRUISING = 3
    PARK_IN_DONE = 4