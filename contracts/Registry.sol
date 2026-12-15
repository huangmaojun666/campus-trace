// SPDX-License-Identifier: MIT
pragma solidity 0.6.12;

contract Registry {
    address public admin;
    mapping(address=>bool) public publishers;
    mapping(address=>bool) public reviewers;
    mapping(bytes32=>address) public owner;
    mapping(bytes32=>uint) public latest;
    mapping(bytes32=>uint) public active;
    enum State { Missing, Pending, Active, Rejected, Expired, Revoked }
    struct Entry {
        bytes32 fileHash;
        bytes32 merkle;
        bytes32 metadata;
        State state;
        address reviewer;
    }
    mapping(bytes32=>mapping(uint=>Entry)) public records;
    event Changed(bytes32 indexed id, uint version, State state, address actor);
    event Roles(address indexed account, bool publish, bool review);

    constructor() public { admin=msg.sender; }
    function setRoles(address account,bool publish,bool review) external {
        require(msg.sender==admin,"admin only");
        publishers[account]=publish;
        reviewers[account]=review;
        emit Roles(account,publish,review);
    }
    function register(bytes32 id,uint v,bytes32 fileHash,bytes32 merkle,bytes32 metadata) external {
        require(publishers[msg.sender],"publisher only");
        require(owner[id]==address(0)||owner[id]==msg.sender,"wrong publisher");
        require(records[id][latest[id]].state!=State.Pending,"pending");
        require(v==latest[id]+1 && v>0,"version");
        owner[id]=msg.sender;
        latest[id]=v;
        records[id][v]=Entry(fileHash,merkle,metadata,State.Pending,address(0));
        emit Changed(id,v,State.Pending,msg.sender);
    }
    function review(bytes32 id,uint v,bool approve) external {
        require(reviewers[msg.sender] && owner[id]!=msg.sender,"independent reviewer");
        Entry storage e=records[id][v];
        require(e.state==State.Pending,"not pending");
        e.reviewer=msg.sender;
        e.state=approve ? State.Active : State.Rejected;
        if(approve){
            uint old=active[id];
            if(old!=0){
                records[id][old].state=State.Expired;
                emit Changed(id,old,State.Expired,msg.sender);
            }
            active[id]=v;
        }
        emit Changed(id,v,e.state,msg.sender);
    }
    function revoke(bytes32 id,uint v) external {
        require(reviewers[msg.sender] && owner[id]!=msg.sender,"independent reviewer");
        require(v!=0 && active[id]==v,"inactive");
        records[id][v].state=State.Revoked;
        active[id]=0;
        emit Changed(id,v,State.Revoked,msg.sender);
    }
}
